# Usar sozinho, com bot próprio

No fim deste guia você manda um livro pelo Telegram e recebe o livro revisado. Precisa de um computador ou servidor com Docker que fique ligado.

## 1. Baixar e configurar

```bash
git clone https://github.com/LeonardoSteinke/librimend && cd librimend
cp .env.example .env
sed -i "s/^LIBRIMEND_API_TOKEN=.*/LIBRIMEND_API_TOKEN=$(openssl rand -hex 32)/" .env
```

Se o seu usuário no servidor não for o 1000 (`id -u`), ajuste `PUID` e `PGID`. Para abrir também MOBI, AZW3 e outros, ponha `FORMATOS=sim`.

## 2. Criar o bot

1. No Telegram, abra [@BotFather](https://t.me/BotFather), mande `/newbot` e escolha um nome.
2. Copie o token para `LIBRIMEND_TELEGRAM_TOKEN` no `.env`.
3. Ligue com `docker compose up -d --build` e mande `/start` ao seu bot. Ele responde com o seu ID.
4. Coloque o ID em `LIBRIMEND_TELEGRAM_IDS` e rode `docker compose up -d` de novo.

Só os IDs da lista são atendidos, e cada pessoa vê apenas os próprios livros. Para mais gente, separe os IDs por vírgula.

## 3. Ligar a IA (recomendado)

Sem IA, só as correções mecânicas são feitas. Para ligar:

```ini
LIBRIMEND_IA=openai
LIBRIMEND_IA_CHAVE=sua-chave
LIBRIMEND_IA_MODELO=nome-do-modelo
```

O modelo precisa aceitar resposta em JSON com esquema. Para outro provedor compatível, mude `LIBRIMEND_IA_URL`.

## 4. Enviar ao Kindle (opcional)

1. Preencha os `LIBRIMEND_SMTP_*`. No Gmail: servidor `smtp.gmail.com`, porta `587` e uma [senha de app](https://support.google.com/accounts/answer/185833), não a senha normal.
2. Na Amazon, em **Conteúdo e dispositivos → Preferências → Documentos pessoais**, autorize esse e-mail como remetente.
3. No bot, mande `/kindle seu-endereco@kindle.com`.

## 5. Biblioteca com site (opcional)

Para guardar os livros prontos no [Calibre-Web Automated](https://github.com/crocodilestick/Calibre-Web-Automated):

```bash
sed -i 's/^LIBRIMEND_EXPORTAR=.*/LIBRIMEND_EXPORTAR=sim/' .env
docker compose --profile biblioteca up -d
```

O site abre na porta 8083 da máquina, visível para a sua rede; troque a senha padrão no primeiro acesso. Cada livro entra uma vez, quando não resta dúvida em aberto. Mudanças feitas depois não atualizam a cópia da biblioteca.

## Uso

| No bot | O que faz |
|---|---|
| mandar um livro | revisa e devolve (até 20 MB, limite do Telegram) |
| `/livros` | lista os seus livros |
| `/kindle endereço` | define o Kindle |
| responder a uma dúvida | usa o seu texto no lugar da sugestão |

Livros maiores, até 100 MB, entram pela pasta `dados/entrada`. O arquivo sai de lá depois de importado; o original fica guardado em `dados/livros`. Com mais de um ID autorizado, livros da pasta não aparecem no bot, porque não têm dono.

## Manutenção

```bash
docker compose logs -f librimend                       # ver o que está acontecendo
git pull && docker compose up -d --build               # atualizar
tar czf librimend-backup.tar.gz .env dados             # backup
```

| Problema | O que verificar |
|---|---|
| O contêiner reinicia sem parar | o log diz qual variável do `.env` falta |
| `Permission denied` em `/dados` | `PUID` e `PGID` diferentes do dono da pasta `dados` |
| O bot não responde | token errado, ou o seu ID fora da lista |
| `Telegram respondeu 409` | outro programa está usando o mesmo token |
| "sem IA" no aviso do livro | chave, modelo ou cota do provedor; o log mostra o motivo |
| Arquivo virou `.recusado` | não é um livro válido, tem DRM, passa de 100 MB ou o formato exige `FORMATOS=sim` |
