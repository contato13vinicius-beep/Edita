# 🎄 Christmas Ambience Studio

Sistema local para criar vídeos **Christmas Ambience** para YouTube a partir de **uma única imagem**:
neve em 3 profundidades, luzes da árvore, estrela, lanternas, janelas, fumaça de chaminés, enfeites e
pessoas/cachorro com movimento sutil — **câmera 100 % estática**, **loop perfeito**, 4K 30 fps H.264.

Tudo roda localmente (Python + NumPy + Pillow + FFmpeg). **Nenhuma API paga ou serviço externo.**

## Requisitos (já verificados neste ambiente — nada precisou ser instalado)

| Item | Versão testada |
|---|---|
| Python | 3.13 |
| NumPy / Pillow | 2.x / 13 |
| FFmpeg + ffprobe (libx264, aac) | 6.1 |

`pip install -r requirements.txt` só é necessário numa máquina nova (numpy e pillow).

## Uso rápido

```bash
cd christmas-ambience
python3 cli.py ui                         # interface em http://127.0.0.1:8765
python3 cli.py demo                       # demo de 20 s em 4K (com áudio de teste)
python3 cli.py render --duration 1h       # 10s | 1h | 2h | 3h | 8h | nº de segundos
python3 cli.py still --t 3 --out f.png    # um frame de prévia
python3 -m unittest discover -s tests -v  # testes
```

Resultados em `output/<nome>/<nome>.mp4`.

## Fluxo recomendado (aprovação antes do vídeo completo)

1. Abra a interface, ajuste neve / luzes / efeitos / áudio. “Atualizar prévia” renderiza um frame.
2. **Gerar DEMO de 20 s (4K)** → assista no próprio navegador.
3. **Aprovar demo** → só então “Renderizar vídeo completo” é liberado (e é bloqueado de novo se você mudar qualquer ajuste).

## Como funciona (e por que o loop é perfeito)

* Todo efeito é função periódica do tempo com número **inteiro** de ciclos por loop: a neve cai `k·H` por loop, luzes/lanternas/estrela/janelas/fumaça/balanço usam senoides com ciclos inteiros. O frame em `t = L` é idêntico ao de `t = 0` (teste automatizado).
* Renderiza-se **um único loop** (`Loop base`, padrão 60 s) em 4K. Para 1 h / 8 h o MP4 final é montado **sem re-codificar** (`-stream_loop` + `-c copy`) junto com o áudio, então 8 h não custam 8 h de render.
* GOP de 1 s, closed-GOP, bt709, yuv420p, `+faststart` → compatível com YouTube.
* Frames são calculados em paralelo (todos os núcleos) e enviados por pipe ao FFmpeg.

### Efeitos

| Efeito | Técnica |
|---|---|
| Neve | ~3 500 flocos em 3 camadas (distantes pequenos/lentos/translúcidos → próximos grandes/desfocados/rápidos), balanço senoidal, rajadas de vento e inclinação. Flocos pintados no céu da imagem original são removidos (opcional) para a neve ser 100 % animada. |
| Luzes da árvore | Detecção automática das lâmpadas (top-hat + filtro de cor) → grupos de fase; cada bulbo pulsa e emite halo dourado suave. |
| Estrela | Halo gaussiano + raios finos que pulsam, com “flare” periódico. |
| Lanternas | Oscilação de 3 senoides (efeito de chama) no vidro + halo laranja. |
| Janelas | Cintilação de “luz de vela” (ruído espacial de baixa frequência × tempo). |
| Fumaça | Baforadas procedurais (sprites de ruído fractal) emitidas em intervalos regulares, sobem, crescem, derivam e somem. |
| Enfeites | Laços da árvore/cerca balançam por rotação mínima (≤ 2°); coroas por cisalhamento de ~1 px; brilhos em ornamentos. |
| Pessoas/cachorro | **Micro-movimento** (respiração/balanço ≤ ~0,5 % da altura; rabo ±11°, cabeça ±2°) em regiões com bordas suaves. Não é caminhada: animar passos exigiria separar os personagens do fundo e inventar pixels, o que deformaria a pintura. |
| Câmera | Totalmente estática; o fundo só muda onde há efeito. |

### Imagens novas

Carregue qualquer imagem na interface (é recortada para 16:9 e ampliada com Lanczos + leve nitidez).
Neve e cintilação de janelas funcionam automaticamente. Estrela, lanternas, fumaça, luzes da árvore e
movimento de pessoas/enfeites dependem de marcações: use as ferramentas do editor (estrela, lanternas,
chaminés, região de luzes, pessoas, laços…) e clique em “Salvar marcações”.

> A ampliação para 4K é interpolação (Lanczos), não IA: a nitidez é a da imagem de origem. Se tiver a
> arte em resolução maior, use-a — o resultado melhora diretamente.

### Áudio

* Várias músicas MP3/WAV/FLAC/M4A/OGG, na ordem da lista (ou embaralhadas), repetindo até a duração pedida.
* **Crossfade de potência igual** configurável entre faixas, fade-in/out global.
* Efeitos ambientes em loop sem emenda (vento, lareira, sinos incluídos — gerados proceduralmente, sem direitos autorais) e seus próprios arquivos.
* Normalização por loudness (EBU R128): música −16 LUFS, ambiências −26 LUFS; controles ficam relativos a isso. Limitador suave evita clipping.
* Mixagem em streaming: 8 h de áudio não consomem memória.
* As faixas `teste_musicbox_*` são só placeholders sintéticos para testar o crossfade — **use suas próprias músicas** (confira os direitos de uso para o YouTube).

### Tamanho dos arquivos

`tamanho ≈ duração × (bitrate de vídeo + 224 kbps) / 8`. Com 30 Mbps: 1 h ≈ 13,6 GB; 8 h ≈ 109 GB.
A interface mostra a estimativa e o espaço livre, e o render é recusado se não houver espaço.
Reduza o bitrate (ex.: 16–20 Mbps) se precisar de arquivos menores.

### Desempenho (referência: 4 núcleos)

~4,2 fps em 4K ⇒ loop de 20 s ≈ 2,5 min; loop de 60 s ≈ 7–8 min. Mais núcleos escalam quase linearmente.

## Estrutura

```
cli.py                  entrada (ui | demo | render | still | job)
ambience/engine.py      composição dos frames
ambience/effects.py     neve, luzes, estrela, lanternas, janelas, fumaça, balanço
ambience/scene.py       cena, recorte 16:9, upscale 4K, limpeza de flocos pintados
ambience/encode.py      render paralelo → FFmpeg H.264
ambience/audio.py       mixer streaming, crossfade, loudness
ambience/synth.py       ambiências e faixas de teste sintéticas
ambience/pipeline.py    vídeo + áudio + montagem final
ambience/server.py      interface local (stdlib)
ui/index.html           interface
scenes/<id>/            background.png + scene.json (marcações)
tests/                  testes automatizados
```
