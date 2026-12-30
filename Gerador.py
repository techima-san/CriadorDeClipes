"""Gera clipes dos melhores momentos de uma partida com gemma4:12b (Ollama) e FFmpeg."""
import array, base64, json, re, shutil, subprocess, threading, time, webbrowser
import urllib.error, urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

OLLAMA = "http://localhost:11434/api/chat"
MODELO = "gemma4:12b"
PORTA = 8001
JANELA = 6           # segundos avaliados por vez
QUADROS = 4          # imagens enviadas por janela
MAX_JANELAS = 300    # em vídeos longos, avalia só as janelas com áudio mais alto
PASTA = Path(__file__).resolve().parent / "clipes"

estado = {"ocupado": False, "status": "", "progresso": 0, "clipes": [], "pasta": ""}


def rodar(*args):
    r = subprocess.run(args, capture_output=True)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace")[-400:])
    return r.stdout


def duracao(video):
    return float(rodar("ffprobe", "-v", "error", "-show_entries", "format=duration",
                       "-of", "csv=p=0", str(video)))


def volume_por_janela(video, total):
    """Volume médio (0 a 1) de cada janela. Sem áudio, devolve zeros."""
    n = max(1, int(total // JANELA))
    try:
        pcm = array.array("h", rodar("ffmpeg", "-v", "error", "-i", str(video), "-vn",
                                     "-ac", "1", "-ar", "4000", "-f", "s16le", "-"))
    except RuntimeError:
        return [0.0] * n
    passo = 4000 * JANELA
    vols = [sum(map(abs, pcm[i * passo:(i + 1) * passo])) / passo for i in range(n)]
    maior = max(vols) or 1
    return [v / maior for v in vols]


def quadros(video, inicio):
    imagens = []
    for k in range(QUADROS):
        t = inicio + (k + 0.5) * JANELA / QUADROS
        jpg = rodar("ffmpeg", "-v", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                    "-vf", "scale=1280:-2", "-f", "image2pipe", "-c:v", "mjpeg", "-")
        if jpg:
            imagens.append(base64.b64encode(jpg).decode())
    return imagens


def consultar(corpo):
    """Chama o Ollama e, se falhar, mostra o motivo informado por ele."""
    req = urllib.request.Request(OLLAMA, json.dumps(corpo).encode(),
                                 {"Content-Type": "application/json"})
    for tentativa in range(6):
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return json.load(r)["message"]["content"]
        except urllib.error.HTTPError as e:
            detalhe = e.read().decode(errors="replace")[:500]
            print("Erro do Ollama:", detalhe)
            raise RuntimeError(f"Ollama {e.code}: {detalhe}") from None
        except (urllib.error.URLError, ConnectionError):
            print(f"Ollama sem resposta, nova tentativa em 10 s ({tentativa + 1}/6)")
            time.sleep(10)
    raise RuntimeError("O Ollama parou de responder. Abra o Ollama e envie o vídeo de novo.")


def avaliar(imagens, jogo, dica):
    schema = {"type": "object", "required": ["abate", "nota", "descricao"], "properties": {
        "abate": {"type": "boolean"}, "nota": {"type": "integer"},
        "descricao": {"type": "string"}}}
    pedido = (f"Estas imagens são quadros em sequência de uma partida de {jogo or 'um jogo'}, "
              "vista pelo jogador que gravou. Marque abate=true SOMENTE se houver sinal claro de "
              "que ESSE jogador destruiu um inimigo: aviso de abate na tela, contador de abates "
              "dele aumentando ou o alvo dele explodindo. Abate de aliado, o próprio veículo "
              "destruído ou apenas tiros não contam. Na dúvida, abate=false. "
              + (f"Como o abate aparece neste jogo: {dica}. " if dica else "")
              + "Dê também uma nota de 0 a 10 para a ação do trecho (menus e deslocamento têm "
                "nota baixa) e descreva em uma frase curta, em português, o que aparece.")
    corpo = {"model": MODELO, "stream": False, "think": False, "format": schema,
             "keep_alive": "5m", "options": {"temperature": 0.2, "num_ctx": 4096},
             "messages": [{"role": "user", "content": pedido, "images": imagens}]}
    try:
        texto = consultar(corpo)
    except RuntimeError:
        # segunda tentativa com metade das imagens, para gastar menos memória
        corpo["messages"][0]["images"] = imagens[::2]
        texto = consultar(corpo)
    try:
        d = json.loads(texto[texto.index("{"):texto.rindex("}") + 1])
        return d["abate"] is True, max(0, min(10, int(d["nota"]))), str(d["descricao"])
    except (ValueError, KeyError, TypeError):
        return False, 0, ""


def processar(video, qtd, tamanho, jogo, dica=""):
    try:
        total = duracao(video)
        estado["status"] = "Analisando o áudio"
        vols = volume_por_janela(video, total)
        janelas = sorted(sorted(range(len(vols)), key=lambda i: -vols[i])[:MAX_JANELAS])
        notas = []
        for k, i in enumerate(janelas):
            estado["status"] = f"Gemma avaliando trecho {k + 1} de {len(janelas)}"
            estado["progresso"] = int(90 * k / len(janelas))
            abate, nota, desc = avaliar(quadros(video, i * JANELA), jogo, dica)
            # abates vêm primeiro; depois a nota, com até 2 pontos do volume do áudio
            notas.append((abate, nota + 2 * vols[i], nota, i * JANELA + JANELA / 2, desc))

        escolhidos = []
        for abate, _, nota, centro, desc in sorted(notas, reverse=True):
            # o abate fica depois do meio do clipe, para mostrar a aproximação
            inicio = max(0, min(centro - tamanho * 0.6, total - tamanho))
            livre = all(abs(inicio - outro) >= tamanho for outro, *_ in escolhidos)
            if (abate or nota >= 5) and livre:
                escolhidos.append((inicio, nota, ("[ABATE] " if abate else "") + desc))
            if len(escolhidos) == qtd:
                break

        for n, (inicio, nota, desc) in enumerate(sorted(escolhidos), 1):
            estado["status"] = f"Cortando clipe {n} de {len(escolhidos)}"
            estado["progresso"] = 90 + int(10 * n / len(escolhidos))
            nome = f"clipe_{n:02d}.mp4"
            rodar("ffmpeg", "-v", "error", "-y", "-ss", str(inicio), "-i", str(video),
                  "-t", str(tamanho), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                  "-pix_fmt", "yuv420p", "-c:a", "aac", str(video.parent / nome))
            estado["clipes"].append({
                "url": f"/clipe/{video.parent.name}/{nome}", "nome": nome, "nota": nota,
                "quando": f"{int(inicio // 60):02d}:{int(inicio % 60):02d}", "descricao": desc})
        estado["progresso"] = 100
        estado["status"] = (f"Pronto: {len(escolhidos)} clipe(s)" if escolhidos
                            else "Nenhum abate ou trecho com nota 5 ou mais")
    except Exception as e:
        estado["status"] = f"Erro: {e}"
    finally:
        video.unlink(missing_ok=True)  # apaga só a cópia enviada
        estado["ocupado"] = False


PAGINA = """<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Clipes da partida</title>
<style>
body{margin:0;background:#1c2127;color:#e8e4d9;font:16px/1.5 system-ui,sans-serif}
main{max-width:700px;margin:auto;padding:24px}h1,a{color:#f2a93b}
label{display:block;margin:12px 0}input{display:block;width:100%;padding:8px;box-sizing:border-box}
button{padding:10px 20px;font:inherit;cursor:pointer}progress{width:100%}
li{margin:12px 0}
</style><body><main><h1>Clipes da partida</h1>
<label>Vídeo da partida<input id="video" type="file" accept="video/*"></label>
<label>Nome do jogo<input id="jogo" placeholder="ex.: World of Tanks HEAT"></label>
<label>Como aparece um abate seu na tela (opcional)
<input id="dica" placeholder="ex.: texto DESTRUÍDO no centro da tela"></label>
<label>Quantidade máxima de clipes<input id="qtd" type="number" value="5" min="1" max="20"></label>
<label>Duração de cada clipe (segundos)<input id="tam" type="number" value="30" min="10" max="120"></label>
<button id="ir">Gerar clipes</button>
<p id="status"></p><progress id="barra" max="100" value="0"></progress>
<p id="pasta"></p><ul id="lista"></ul></main><script>
const $ = id => document.getElementById(id);
let enviando = false;
$("ir").onclick = async () => {
  const f = $("video").files[0];
  if (!f) { $("status").textContent = "Escolha um vídeo."; return; }
  enviando = true; $("ir").disabled = true; $("status").textContent = "Enviando o vídeo";
  const q = new URLSearchParams({nome:f.name, jogo:$("jogo").value, dica:$("dica").value,
                                 qtd:$("qtd").value, tam:$("tam").value});
  try {
    const r = await fetch("/enviar?" + q, {method:"POST", headers:{"X-Clipes":"1"}, body:f});
    if (!r.ok) alert("Não foi possível enviar. Há outro vídeo em análise?");
  } catch { alert("Falha no envio."); }
  enviando = false;
};
async function atualizar(){
  try {
    const e = await (await fetch("/estado")).json();
    if (!enviando) {
      $("status").textContent = e.status; $("barra").value = e.progresso;
      $("ir").disabled = e.ocupado;
      $("pasta").textContent = e.pasta && "Pasta dos clipes: " + e.pasta;
      $("lista").replaceChildren(...e.clipes.map(c => {
        const li = document.createElement("li"), a = document.createElement("a");
        a.href = c.url; a.download = c.nome; a.textContent = c.nome;
        li.append(a, ` (em ${c.quando}, nota ${c.nota}) ${c.descricao}`);
        return li;
      }));
    }
  } catch { $("status").textContent = "Servidor desligado"; }
  setTimeout(atualizar, 1500);
}
atualizar();
</script></body></html>"""


class Web(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def enviar(self, dados, tipo):
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        clipe = re.fullmatch(r"/clipe/(\d{8}_\d{6})/(clipe_\d\d\.mp4)", self.path)
        if self.path == "/":
            self.enviar(PAGINA.encode(), "text/html; charset=utf-8")
        elif self.path == "/estado":
            self.enviar(json.dumps(estado).encode(), "application/json")
        elif clipe and (arq := PASTA / clipe[1] / clipe[2]).is_file():
            self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Content-Length", str(arq.stat().st_size))
            self.end_headers()
            with arq.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)
        else:
            self.send_error(404)

    def do_POST(self):
        url = urlparse(self.path)
        if url.path != "/enviar" or self.headers.get("X-Clipes") != "1" or estado["ocupado"]:
            return self.send_error(403)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        pasta = PASTA / f"{datetime.now():%Y%m%d_%H%M%S}"
        pasta.mkdir(parents=True, exist_ok=True)
        estado.update(ocupado=True, status="Recebendo o vídeo", progresso=0, clipes=[],
                      pasta=str(pasta))
        video = pasta / ("original" + Path(q.get("nome", "v.mp4")).suffix)
        try:
            falta = int(self.headers["Content-Length"])
            with video.open("wb") as f:
                while falta:
                    bloco = self.rfile.read(min(falta, 1 << 20))
                    if not bloco:
                        raise OSError("envio interrompido")
                    f.write(bloco)
                    falta -= len(bloco)
            args = (video, max(1, min(20, int(q.get("qtd") or 5))),
                    max(10, min(120, int(q.get("tam") or 30))), q.get("jogo", ""), q.get("dica", ""))
        except Exception as e:
            video.unlink(missing_ok=True)
            estado.update(ocupado=False, status=f"Erro no envio: {e}")
            return self.send_error(400)
        threading.Thread(target=processar, args=args, daemon=True).start()
        self.enviar(b"{}", "application/json")


if __name__ == "__main__":
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        raise SystemExit("Instale o FFmpeg e deixe-o no PATH (winget install Gyan.FFmpeg).")
    servidor = ThreadingHTTPServer(("127.0.0.1", PORTA), Web)
    url = f"http://127.0.0.1:{PORTA}"
    print(f"Abra {url}  (Ctrl+C para sair)")
    threading.Timer(1, webbrowser.open, [url]).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass