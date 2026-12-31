<p align="center"><img src="assets/logo.svg" alt="Librimend: e-books revisados, prontos para ler" width="640"></p>

<p align="center">
  <a href="https://github.com/LeonardoSteinke/librimend/actions/workflows/testes.yml"><img src="https://github.com/LeonardoSteinke/librimend/actions/workflows/testes.yml/badge.svg" alt="Testes"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-1f3a3d" alt="Python 3.11 ou mais novo">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licen%C3%A7a-MIT-d9603b" alt="Licença MIT"></a>
  <a href="https://buymeacoffee.com/leonardosteinke"><img src="https://img.shields.io/badge/apoiar-um%20caf%C3%A9-ffdd00?logo=buymeacoffee&logoColor=black" alt="Apoiar com um café"></a>
  <a href="https://www.linkedin.com/in/leonardo-steinke/"><img src="https://img.shields.io/badge/LinkedIn-conectar-0a66c2" alt="Conectar no LinkedIn"></a>
</p>

Sabe aquele e-book com palavras par tidas no meio, falas entre aspas misturadas com travessão e um sumário que não funciona? O Librimend conserta. Você manda o livro, ele revisa, pergunta quando tem dúvida e devolve pronto para ler no Kindle ou em qualquer leitor.

*Librimend proofreads e-books written in Portuguese (EPUB, plus MOBI, AZW3 and others through Calibre): broken words, dialogue marks, table of contents and metadata. The AI only suggests; every change is checked by code. Docs are in Portuguese.*

## Antes e depois

| Como veio | Como fica |
|---|---|
| O menino joga va bola na rua. | O menino jogava bola na rua. |
| - Vamos - disse ela. | — Vamos — disse ela. |
| Ele sentou -se perto do rio. | Ele sentou-se perto do rio. |
| Voltaram á casa do velho. | Voltaram à casa do velho. |
| `cap03.xhtml` | Capítulo 3 — A chuva |

## O que ele faz

- **Corrige o texto:** palavras partidas ou coladas, parágrafos cortados, travessões, "á" por "à".
- **Arruma o livro:** refaz o sumário, padroniza os capítulos, tira propaganda de sites e completa título, autor, série e sinopse.
- **Pergunta na dúvida:** até 10 perguntas por livro. Você aplica, recusa ou escreve a resposta certa.
- **Entrega:** baixa o EPUB revisado, envia ao Kindle ou manda para a sua biblioteca.
- **Volta atrás:** o original fica guardado, e desfazer leva um toque.

### A IA sugere, o código confere

A IA nunca escreve no livro. Ela devolve sugestões, e cada uma só vale se passar nas regras: unir ou separar palavras, por exemplo, **não pode mudar nenhuma letra**. No fim, o texto novo é comparado com o original. Se algo sumiu, o livro não é alterado.

```mermaid
flowchart LR
  A[EPUB] --> B[Correções mecânicas] --> C[IA sugere] --> D{Passou nas regras?}
  D -- sim --> E[Aplica]
  D -- não --> F[Pergunta a você]
  E --> G{Texto intacto?}
  F --> G
  G -- sim --> H[Livro pronto]
  G -- não --> I[Fica o original]
```

## Escolha como usar

| | Para quem | Comece por |
|---|---|---|
| 🖥️ **Só o revisor** | quer corrigir um arquivo pelo terminal | [abaixo](#só-o-revisor) |
| 🤖 **Com bot próprio** | quer mandar o livro pelo Telegram e receber pronto | [docs/ISOLADO.md](docs/ISOLADO.md) |
| 🔌 **No seu bot** | já tem um bot ou programa e quer ligar os dois | [docs/INTEGRAR.md](docs/INTEGRAR.md) |

### Só o revisor

Precisa de Python 3.11 ou mais novo, sem nenhuma outra biblioteca.

```bash
git clone https://github.com/LeonardoSteinke/librimend && cd librimend
sudo apt install wbrazilian      # dicionário de português (Debian/Ubuntu)
python3 -m librimend checar livro.epub
python3 -m librimend revisar livro.epub revisado.epub --sem-ia
```

Para usar IA, defina o provedor antes e tire o `--sem-ia`:

```bash
export LIBRIMEND_IA=openai LIBRIMEND_IA_CHAVE=sua-chave LIBRIMEND_IA_MODELO=nome-do-modelo
```

Serve qualquer servidor compatível com a API da OpenAI que aceite respostas em JSON com esquema, inclusive local: basta mudar `LIBRIMEND_IA_URL`. Quem usa o Codex CLI pode pôr `LIBRIMEND_IA=codex` (fora do Docker).

### Com Docker

```bash
git clone https://github.com/LeonardoSteinke/librimend && cd librimend
cp .env.example .env             # preencha o LIBRIMEND_API_TOKEN e o que for usar
docker compose up -d --build
```

Copie um EPUB para `dados/entrada` e ele entra na fila. O passo a passo, com bot e Kindle, está em [docs/ISOLADO.md](docs/ISOLADO.md).

### Outros formatos

O Librimend trabalha em EPUB. Com o [Calibre](https://calibre-ebook.com) instalado, ele também abre MOBI, AZW, AZW3, PRC, FB2, DOCX, ODT, RTF, LIT e PDB: converte na entrada e devolve **em EPUB**, que o envio ao Kindle aceita.

- **No terminal:** `sudo apt install calibre`.
- **No Docker:** ponha `FORMATOS=sim` no `.env` e rode `docker compose up -d --build`. A imagem passa de 184 MB para 2 GB.

## Bom saber

- **Só livros em português.** Não abre livro com DRM nem PDF, porque a conversão de PDF estraga o texto.
- **Privacidade.** Com IA ligada, trechos do livro vão para o provedor que você escolher. Sem IA, nada sai da sua máquina, mas só as correções mecânicas são feitas.
- **Custo.** O uso da IA é cobrado pelo seu provedor, na sua chave.
- **Não é perfeito.** Uma palavra lida errado que também exista em português pode passar.
- **Direitos autorais.** Use com livros que você pode ter e modificar. Páginas de créditos e direitos são mantidas.

## Contribuir

Achou um erro? [Abra uma issue](https://github.com/LeonardoSteinke/librimend/issues) com o trecho antes e depois, sem anexar o livro. Para mexer no código, rode `python3 -m unittest`; os testes usam um livro inventado.

## Apoiar

O Librimend é gratuito. Se ele salvou a sua leitura, um café ajuda a mantê-lo:

<a href="https://buymeacoffee.com/leonardosteinke"><img src="https://img.shields.io/badge/Me%20pague%20um%20caf%C3%A9-ffdd00?style=for-the-badge&logo=buymeacoffee&logoColor=black" alt="Me pague um café"></a>

## Contato

Feito por Leonardo Steinke. Vamos nos conectar no [LinkedIn](https://www.linkedin.com/in/leonardo-steinke/).

## Licença

[MIT](LICENSE). O Calibre-Web Automated, opcional, e o dicionário `wbrazilian` são projetos de terceiros, com licenças próprias.
