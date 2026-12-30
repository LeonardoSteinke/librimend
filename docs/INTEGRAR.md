# Ligar ao bot ou programa que você já tem

O Librimend roda como um serviço local com uma API HTTP. O seu bot manda o livro, mostra as dúvidas e entrega o resultado, com o visual e as regras dele.

## 1. Subir o serviço

Siga o passo 1 de [ISOLADO.md](ISOLADO.md) e **deixe `LIBRIMEND_TELEGRAM_TOKEN` vazio**. Não use aqui o token do seu bot: dois programas lendo o mesmo bot perdem mensagens.

```bash
docker compose up -d --build
curl http://127.0.0.1:8090/saude
```

A API só atende na própria máquina. Se o seu bot roda em outro contêiner, ponha os dois na mesma rede do Docker e use `http://librimend:8090`. Para outra máquina, use VPN ou proxy com HTTPS.

## 2. Conversar com a API

Todas as rotas, menos `/saude`, pedem o cabeçalho `Authorization: Bearer <LIBRIMEND_API_TOKEN>`.

| Rota | O que faz |
|---|---|
| `POST /livros?nome=x.epub&dono=ana` | envia o livro no corpo (até 100 MB) e devolve o `id`; a extensão em `nome` diz o formato |
| `GET /livros?dono=ana` | lista os livros |
| `GET /livros/{id}` | estado, correções, avisos e perguntas |
| `POST /livros/{id}/respostas` | `{"pergunta": "0", "resposta": "s"}` |
| `GET /livros/{id}/arquivo` | baixa o EPUB atual |
| `POST /livros/{id}/kindle` | envia por e-mail; `{"email": "x@kindle.com"}` é opcional |
| `POST /livros/{id}/desfazer` | volta ao original |
| `POST /livros/{id}/revisar` | revisa de novo, a partir do original |
| `DELETE /livros/{id}` | apaga o livro e o original |

- **Estados:** `na fila` → `revisando` → `pronto` ou `falhou`. Depois de desfazer, `original`.
- **Respostas:** `s` aplica a sugestão, `n` deixa como está, e qualquer outro texto é usado no lugar.
- **Dono:** é só um rótulo seu, como o ID do usuário. Quem tem o token acessa todos os livros; separar os usuários é papel do seu bot.
- **Erros:** vêm como `{"erro": "motivo"}`, com 401 (token), 404 (não existe) ou 422 (pedido recusado, com texto pronto para mostrar).

```bash
curl -H "Authorization: Bearer $TOKEN" --data-binary @livro.epub "http://127.0.0.1:8090/livros?nome=livro.epub&dono=ana"
```

Um livro pronto:

```json
{
  "id": "3f9c0a1b2d4e", "titulo": "Livro", "autor": "Ana", "dono": "ana", "estado": "pronto",
  "feito": ["4 palavras partidas ou coladas corrigidas", "sumário refeito (12 itens)"],
  "avisos": [], "com_ia": true,
  "perguntas": [{"id": "0", "tipo": "troca", "sugestao": "sombra", "texto": "❓ Livro\nNo trecho: …"}]
}
```

## 3. Saber quando terminou

- **Webhook:** defina `LIBRIMEND_WEBHOOK`. A cada mudança chega um `POST` com `{"evento": "revisando" | "pronto" | "falhou", "livro": {…}}`. Com `LIBRIMEND_WEBHOOK_TOKEN`, ele vem também no cabeçalho `Authorization: Bearer`; confira-o antes de confiar no aviso. O aviso não é repetido se o seu programa estiver fora do ar.
- **Consulta:** se o seu bot não recebe conexões, consulte `GET /livros/{id}` a cada poucos segundos.

De dentro do Docker, `127.0.0.1` é o próprio contêiner: o webhook precisa apontar para um endereço que ele alcance.

## 4. Exemplo em Python

[`exemplos/cliente.py`](../exemplos/cliente.py) é um cliente pronto, sem dependências. Copie para o seu projeto:

```python
from cliente import Librimend

lm = Librimend("http://127.0.0.1:8090", token)
livro = lm.espera(lm.envia("livro.epub", dono="ana")["id"])
for p in livro["perguntas"]:
    lm.responde(livro["id"], p["id"], input(p["texto"] + "\n[s/n/texto] "))
lm.baixa(livro["id"], "revisado.epub")
```

Em um bot, a ligação costuma ser esta:

| No seu bot | Na API |
|---|---|
| chegou um documento `.epub` | `envia(...)`, com `dono` = ID do usuário |
| webhook ou consulta disse `pronto` | mostrar `feito`, `avisos` e um botão para cada pergunta |
| tocou em **Aplicar** ou **Deixar como está** | `responde(id, pergunta, "s")` ou `"n"` |
| respondeu com texto | `responde(id, pergunta, texto)` |
| tocou em **Baixar** ou **Enviar ao Kindle** | `baixa(...)` ou `kindle(...)` |

Antes de cada ação, confira se o `dono` do livro é quem tocou no botão.
