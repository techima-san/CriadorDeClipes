# Gerador de Clipes de Partidas

Aplicativo em Python que analisa a gravação de uma partida com um modelo Gemma 4 local (via Ollama) e gera os melhores momentos em arquivos de vídeo separados, dando preferência a trechos em que você destrói inimigos. O vídeo é processado no seu computador.

## Requisitos

- Windows 10 ou 11
- Placa NVIDIA com 6 GB de VRAM ou mais (recomendado)
- Python 3.8 ou superior
- Ollama atualizado
- FFmpeg (inclui o `ffprobe`)
- Espaço livre em disco para o modelo, o vídeo e os clipes

## 1. Instalar o Python

```powershell
winget install Python.Python.3.12
```

Abra um terminal novo e confira com `py --version`.

**Dependências do Python:** nenhuma. O programa usa apenas a biblioteca padrão, portanto não é preciso rodar `pip install`.

## 2. Instalar o FFmpeg

```powershell
winget install Gyan.FFmpeg
```

Abra um terminal novo e confira com `ffmpeg -version` e `ffprobe -version`.

## 3. Instalar o Ollama

```powershell
winget install Ollama.Ollama
```

Abra o Ollama e acesse <http://localhost:11434>. Deve aparecer `Ollama is running`.

## 4. Escolher o modelo pela VRAM

Para ver a sua VRAM, rode `nvidia-smi` ou abra Gerenciador de Tarefas → Desempenho → GPU.

| VRAM | Comando | Download aproximado |
|---|---|---|
| 6 GB | `ollama pull gemma4:e2b-it-qat` | 4,3 GB |
| 8 GB | `ollama pull gemma4:e4b-it-qat` | 6,1 GB |
| 10 GB | `ollama pull gemma4:12b-it-qat` | 7,2 GB |
| 12 a 16 GB | `ollama pull gemma4:12b` | 8 GB |
| 24 GB ou mais | `ollama pull gemma4:26b-a4b-it-qat` | 16 GB |

São pontos de partida: o uso real de memória é maior que o download e varia com o contexto e os outros programas abertos. Se faltar memória, use o modelo da linha anterior da tabela. Modelos menores tendem a errar mais na identificação de abates. Sem placa compatível, o Ollama usa o processador, o que é bem mais lento.

Depois de baixar, abra o `Gerador.py` e ajuste esta linha com o nome do modelo escolhido:

```python
MODELO = "gemma4:12b"
```

Teste o modelo:

```powershell
ollama run gemma4:12b "olá"
```

(troque pelo nome que você baixou)

## 5. Executar

Na pasta onde está o `Gerador.py`:

```powershell
py .\Gerador.py
```

O navegador abre em <http://127.0.0.1:8001>. Para sair, pressione `Ctrl+C` no terminal.

## Como usar

1. **Vídeo da partida:** selecione o arquivo gravado (por exemplo, MP4).
2. **Nome do jogo:** ex.: `World of Tanks HEAT`.
3. **Como aparece um abate seu na tela:** opcional, mas ajuda muito. Descreva o aviso, ícone ou texto que o jogo mostra.
4. **Quantidade máxima de clipes:** de 1 a 20.
5. **Duração de cada clipe:** de 10 a 120 segundos.
6. Clique em **Gerar clipes** e aguarde. A página mostra o progresso.
7. Ao terminar, baixe os clipes pelos links ou abra a pasta indicada.

Os arquivos ficam em `clipes\AAAAMMDD_HHMMSS\clipe_01.mp4`, `clipe_02.mp4` e assim por diante. A cópia enviada ao programa é apagada no fim; o vídeo original não é alterado.

## Como os momentos são escolhidos

- O vídeo é dividido em trechos de 6 segundos, com 4 imagens cada.
- Trechos em que o modelo identifica um abate seu vêm primeiro, marcados com `[ABATE]`.
- As vagas restantes vão para trechos com nota de ação 5 ou mais.
- O volume do áudio ajuda no desempate.
- Em vídeos com mais de 30 minutos, são analisados os 300 trechos de áudio mais alto.

A IA pode errar. Confira os clipes antes de publicar. Comece testando com um vídeo de 3 a 5 minutos.

## Solução de problemas

| Problema | O que fazer |
|---|---|
| `Instale o FFmpeg...` | Instale o FFmpeg e abra um terminal novo. |
| `WinError 10061` | O Ollama não está respondendo. Abra-o e envie o vídeo de novo. |
| `model not found` | Rode o `ollama pull` e confira a linha `MODELO`. |
| `out of memory` | Feche o jogo e o OBS, ou use um modelo menor. |
| `CUDA error: shared object initialization failed` | Rode `setx CUDA_MODULE_LOADING EAGER` e reinicie o Ollama. Se continuar, rode `setx OLLAMA_FLASH_ATTENTION 0`, reinicie de novo e atualize o driver da NVIDIA. |
| Porta 8001 em uso | Feche a outra janela do programa ou mude `PORTA` no código. |

Os registros do Ollama ficam em `%LOCALAPPDATA%\Ollama\server.log`.
