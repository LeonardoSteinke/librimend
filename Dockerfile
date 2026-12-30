FROM python:3.13-slim
# FORMATOS=sim instala o Calibre, que abre MOBI, AZW3 e outros (a imagem chega a 2 GB)
ARG FORMATOS=
RUN apt-get update && apt-get install -y --no-install-recommends wbrazilian $([ "$FORMATOS" = sim ] && echo calibre) && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY librimend ./librimend
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LIBRIMEND_DADOS=/dados LIBRIMEND_API_HOST=0.0.0.0
USER 1000:1000
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8090/saude', timeout=4)"]
ENTRYPOINT ["python", "-m", "librimend"]
CMD ["servidor"]
