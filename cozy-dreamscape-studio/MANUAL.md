# Cozy Dreamscape Studio — Manual

Ferramenta **100 % local** que transforma um vídeo curto em loop perfeito num vídeo longo (30 min a 12 h) com playlist, sons ambientes e textos para o YouTube. Usa FFmpeg/FFprobe; **sem IA, sem APIs, sem nuvem, sem custo**. A interface só escuta em `127.0.0.1`.

## Como iniciar (sem o Claude)
* **Windows:** duplo clique em `Iniciar.bat`
* **macOS / Linux:** `./iniciar.sh`
* Ou: `python3 cli.py ui` → abre http://127.0.0.1:8770

Requisitos: Python 3.9+, `numpy` (`python3 -m pip install numpy`), FFmpeg com libx264/libx265/aac no PATH. Os iniciadores só **verificam** e avisam; nada é instalado sozinho. `python3 cli.py doctor` mostra FFmpeg e a GPU detectada.

## Fluxo em 5 passos
1. **Vídeo** — arraste um MP4/MOV/WebM (ou cole o caminho para não copiar o arquivo). O programa mostra resolução, FPS, duração e tamanho, e analisa a emenda fim→início.
2. **Duração e loop** — escolha 30 min … 12 h ou personalizada. Clique em **Prévia do loop (60 s)** e assista.
3. **Música / Sons ambientes** — adicione MP3/WAV/AAC/FLAC, ordene, escolha aleatório, volumes, fades e crossfade. Normalização automática de volume (música −16 LUFS, ambiências −26 LUFS). Sem música? Marque *Exportar sem música*.
4. **Exportação** — modo, resolução, FPS, H.264/H.265, pasta e nome. O painel à direita mostra o plano e o tamanho estimado.
5. **Exportar** — progresso real, tempo decorrido/restante, bytes escritos, espaço livre e botão **Cancelar**. Ao final o arquivo é **validado** (duração, resolução, nº exato de frames, keyframes, áudio e emendas).

## Como o loop funciona
* **Emenda perfeita** (auto-detectado): o clipe é repetido por *stream copy* — **sem recompressão**, qualidade idêntica, velocidade original, nº de frames exato (1 h a 30 fps = 108 000 frames).
* **Emenda com salto**: aplica um **crossfade só na junção** (duração ajustável; padrão 1,5 s) e repete. Não usa reprodução reversa. Em neve, crossfades longos podem mostrar flocos duplicados por instantes — use o menor valor aceitável.
* Só o clipe curto é recodificado (quando necessário); o resto é cópia. Por isso 12 h não demoram 12 h.

## Modos
| Modo | O que faz |
|---|---|
| **Fast** | Repetição direta sempre que possível; se precisar mudar algo, recodifica o clipe com preset rápido/GPU. |
| **Balanced** | CRF moderado (x264 17 / x265 21), GPU quando disponível. |
| **Maximum** | CRF baixo, preset lento, **somente CPU**. |

Resolução maior que a original **nunca** faz upscale; FPS maior que o original repete frames (sem interpolação). Se nada precisa mudar, todos os modos usam cópia direta (recomprimir só pioraria a imagem). GPU suportada: NVENC, QuickSync, VideoToolbox, AMF, VAAPI (testadas na detecção).

## YouTube (opcional)
Título/descrição/tags a partir de **modelos editáveis** (`{theme} {duration} {channel} {chapters} {hashtags} {tags}`), capítulos com timestamps exatos das músicas (mesmo agendamento do mixer), thumbnail por frame e exportação em `.txt`. Nada é enviado ao YouTube.

## Projetos
Salvar/abrir/duplicar projetos, playlists, presets (Christmas, Winter, Autumn, Rain, Fireplace, Storm, Old Village, Forest Night + os seus), histórico de exportações com *Reutilizar config*. Dados em `data/` (JSON).

## Segurança dos arquivos
Uploads vão para `data/uploads/` com nome único; o original nunca é alterado; o destino nunca sobrescreve (cria `_2`, `_3`…) e é recusado se igual ao original. Arquivos temporários ficam na pasta de destino e são apagados.

## Linha de comando
```
python3 cli.py analyze video.mp4
python3 cli.py export video.mp4 --hours 1 --out-dir ~/Videos --name Meu.mp4 --music a.mp3 b.mp3 --ambience lareira vento_suave
```
Ambiências incluídas (geradas proceduralmente): vento_suave, lareira, sinos_natalinos, chuva, tempestade, neve_tempestade, natureza_noite, conversas_distantes, vila_antiga.

## Tamanho dos arquivos
`tamanho ≈ duração × (bitrate do vídeo + 224 kbps) / 8`. Um vídeo de 31 Mbps → ≈ 14 GB/hora, ≈ 168 GB para 12 h. Use H.265 + redução de resolução se precisar de arquivos menores.
