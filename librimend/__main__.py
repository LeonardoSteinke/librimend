"""Linha de comando: python -m librimend -h"""
import argparse, json, logging, os, sys, tempfile, threading

from . import __version__, api, bot, epub, formatos, ia, revisao
from .config import Config
from .servico import Servico


def servidor(cfg):
    s = Servico(cfg, ia.cria(cfg)); h = api.cria(cfg, s)
    if cfg.webhook: s.ouvintes.append(s.webhook)
    alvos = [s.trabalha, s.vigia]
    if cfg.telegram_token: alvos.append(bot.Bot(cfg, s).roda)
    for a in alvos: threading.Thread(target=a, daemon=True).start()
    logging.getLogger('librimend').info('Librimend %s em %s:%s | IA: %s | bot: %s', __version__, cfg.api_host, cfg.api_porta, cfg.ia, 'sim' if cfg.telegram_token else 'não')
    try: h.serve_forever()
    except KeyboardInterrupt: pass


def revisar(a, cfg):
    if formatos.confere(a.entrada) == 'epub': return _revisar(a, cfg)
    with tempfile.TemporaryDirectory(prefix='librimend-') as d:
        print('Convertendo para EPUB…', file=sys.stderr); formatos.converte(a.entrada, d + '/livro.epub'); a.entrada = d + '/livro.epub'; _revisar(a, cfg)


def _revisar(a, cfg):
    f = None if a.sem_ia else ia.cria(cfg)
    base = revisao.vocabulario(dicionario=a.dicionario or cfg.dicionario)
    if not base: print('Aviso: nenhum dicionário de português encontrado; palavras partidas podem passar. No Debian/Ubuntu: apt install wbrazilian', file=sys.stderr)
    meta = revisao.le_meta(a.entrada); tmp = a.saida + '.parcial'
    try:
        rel = revisao.revisa(a.entrada, tmp, meta, base, f); revisao.grava_meta(tmp, a.saida, rel['meta'])
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
    print(revisao.mensagem(meta['titulo'] or a.entrada, rel))
    for q in rel['perguntas']: print('\n' + revisao.pergunta(meta['titulo'], q).rpartition('\nPara outra resposta')[0])


def main():
    p = argparse.ArgumentParser(prog='librimend', description='Revisa e-books EPUB em português. Nunca altera o arquivo de entrada.')
    p.add_argument('--version', action='version', version=__version__)
    s = p.add_subparsers(dest='acao', required=True, metavar='ação')
    s.add_parser('servidor', help='API, pasta de entrada e bot do Telegram')
    x = s.add_parser('revisar', help='revisão completa de um livro'); x.add_argument('entrada'); x.add_argument('saida')
    x.add_argument('--sem-ia', action='store_true', help='só as correções mecânicas'); x.add_argument('--dicionario', help='arquivo com uma palavra por linha')
    x = s.add_parser('checar', help='relatório de problemas, sem alterar nada'); x.add_argument('livros', nargs='+')
    x = s.add_parser('corrigir', help='só o texto, com as opções escolhidas por você'); x.add_argument('entrada'); x.add_argument('saida')
    x.add_argument('--aspas', action='store_true', help='falas entre aspas viram falas com travessão'); x.add_argument('--juntar', action='store_true', help='une parágrafos cortados no meio')
    x.add_argument('--colados', action='store_true', help='ajeita —fala,— disse Fulano.'); x.add_argument('--trocas', help='JSON [["errado", "certo"], ...]')
    x = s.add_parser('padronizar', help='só o sumário e os nomes dos capítulos'); x.add_argument('entrada'); x.add_argument('saida')
    x = s.add_parser('comparar', help='confere se nenhuma letra se perdeu'); x.add_argument('antigo'); x.add_argument('novo')
    a = p.parse_args(); logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    if getattr(a, 'saida', None) and a.saida == a.entrada: p.error('a saída deve ser outro arquivo')
    try:
        if a.acao == 'servidor': servidor(Config())
        elif a.acao == 'revisar': revisar(a, Config())
        elif a.acao == 'checar':
            for l in a.livros: epub.checar(l)
        elif a.acao == 'corrigir':
            t = ()
            if a.trocas:
                with open(a.trocas, encoding='utf-8') as f: t = json.load(f)
            print(dict(epub.corrigir(a.entrada, a.saida, a.aspas, a.juntar, t, a.colados)))
        elif a.acao == 'padronizar':
            n, l = epub.padronizar(a.entrada, a.saida); print(dict(n), l)
        else: sys.exit(epub.comparar(a.antigo, a.novo))
    except revisao.Falha as e: sys.exit(f'Livro não alterado: {e}')


if __name__ == '__main__': main()
