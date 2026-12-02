#!/usr/bin/env python3
"""Acrescenta seis alunos ficticios pela API, preservando os registros existentes."""
import argparse
from datetime import datetime, timedelta, timezone
import getpass
import json
import secrets
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

BASE_GCP = 'https://gymflow-frontend-qywzrohxza-uc.a.run.app'
SENHA_ALUNOS = 'senha123'
MESES = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho',
         'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro')
EXERCICIOS = {
    'A': [('Supino reto', 'Peito', 3, 12, 20),
          ('Remada baixa', 'Costas', 3, 12, 25),
          ('Desenvolvimento com halteres', 'Ombros', 3, 10, 8),
          ('Tríceps na polia', 'Tríceps', 3, 12, 12)],
    'B': [('Agachamento com halter', 'Pernas', 3, 12, 12),
          ('Leg press', 'Pernas', 3, 12, 60),
          ('Mesa flexora', 'Posteriores de coxa', 3, 12, 20),
          ('Cadeira extensora', 'Quadríceps', 3, 12, 20),
          ('Elevação de panturrilhas', 'Panturrilhas', 3, 15, 20)],
}


def plano(hoje):
    def aluno(nome, email, peso, altura, status, fichas, mensalidades):
        return dict(nome=nome, email=email+'@example.com', peso=peso, altura=altura,
                    status=status, fichas=fichas, mensalidades=[dict(
                        vencimento=(hoje+timedelta(days=dias)).isoformat(), forma=forma
                    ) for dias, forma in mensalidades])
    return [
        aluno('Ana Martins', 'ana.martins', 64, 1.65, 'ATIVO',
              [('A', 'concluido'), ('B', 'pendente')], [(-20, 'PIX'), (20, None)]),
        aluno('Bruno Oliveira', 'bruno.oliveira', 82, 1.80, 'ATIVO',
              [('B', 'parcial')], [(5, 'CARTAO')]),
        aluno('Carla Souza', 'carla.souza', 70, 1.68, 'INADIMPLENTE',
              [('A', 'pendente')], [(-10, None)]),
        aluno('Diego Santos', 'diego.santos', 90, 1.85, 'INADIMPLENTE',
              [('A', 'pendente'), ('B', 'pendente')], [(-40, None), (-10, None)]),
        aluno('Elisa Costa', 'elisa.costa', 58, 1.60, 'INATIVO',
              [('A', 'concluido')], [(-30, 'DINHEIRO')]),
        aluno('Felipe Almeida', 'felipe.almeida', 76, 1.74, 'INATIVO',
              [('B', 'pendente')], [(-15, None)]),
    ]


def gerar_cpf(ocupados):
    while True:
        numeros = [secrets.randbelow(10) for _ in range(9)]
        for tamanho in (9, 10):
            resto = sum(n * (tamanho+1-i) for i, n in enumerate(numeros)) % 11
            numeros.append(0 if resto < 2 else 11-resto)
        cpf = ''.join(map(str, numeros))
        if len(set(cpf)) > 1 and cpf not in ocupados:
            ocupados.add(cpf)
            return cpf


class Api:
    def __init__(self, base):
        parsed = urlsplit(base)
        if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.path not in ('', '/')
                or (parsed.scheme == 'http' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'))):
            raise ValueError('Use o HTTPS do frontend ou http://localhost:8081 para o ambiente local.')
        self.base = base.rstrip('/')
        self.token = None

    def request(self, rota, metodo='GET', dados=None, token=None):
        headers = {'Content-Type': 'application/json; charset=utf-8'}
        credencial = token if token is not None else self.token
        if credencial:
            headers['Authorization'] = 'Bearer '+credencial
        body = None if dados is None else json.dumps(dados, ensure_ascii=False).encode('utf-8')
        req = Request(self.base+'/api/'+rota, data=body, headers=headers, method=metodo)
        try:
            with urlopen(req, timeout=60) as resposta:
                return json.load(resposta)
        except HTTPError as erro:
            mensagem = 'Confira os dados e as permissões de acesso.'
            if erro.code == 401:
                mensagem = 'E-mail ou senha incorretos, ou sessão expirada.'
            elif erro.code >= 500:
                mensagem = 'Serviço indisponível ou operação demorada. Confira os logs.'
            raise RuntimeError(f'{metodo} {rota}: HTTP {erro.code}. {mensagem}') from None
        except (URLError, TimeoutError):
            # Nao repetir escritas: o servidor pode ter gravado antes da perda da resposta.
            raise RuntimeError(f'Falha de conexão em {metodo} {rota}. Confira os registros antes de tentar novamente.') from None

    def login(self, email, senha, perfil):
        resposta = self.request('autenticar', 'POST', dict(username=email, senha=senha, perfil=perfil), token='')
        if resposta.get('perfil') != perfil or not resposta.get('token'):
            raise RuntimeError('O login não retornou uma sessão válida para este portal.')
        if perfil == 'ADMIN':
            self.token = resposta['token']
        return resposta['token']


def popular(api, alunos, mostrar=print):
    existentes = api.request('listarAlunos')
    por_email = {a['email'].strip().lower(): a for a in existentes}
    cpfs = {''.join(c for c in a.get('cpf', '') if c.isdigit()) for a in existentes}
    resumo = dict(alunos=0, fichas=0, mensalidades=0, preservados=0)
    for pessoa in alunos:
        if pessoa['email'].lower() in por_email:
            mostrar('[PRESERVADO] '+pessoa['nome']+': e-mail já cadastrado; dados e senha mantidos.')
            resumo['preservados'] += 1
            continue
        aluno = api.request('cadastrarAluno', 'POST', dict(
            nome=pessoa['nome'], email=pessoa['email'], peso=pessoa['peso'], altura=pessoa['altura'],
            cpf=gerar_cpf(cpfs), senha=SENHA_ALUNOS))
        aluno_id = aluno['id']
        por_email[pessoa['email'].lower()] = aluno
        resumo['alunos'] += 1
        mostrar('[CRIADO] '+pessoa['nome']+' — '+pessoa['email'])
        token_aluno = api.login(pessoa['email'], SENHA_ALUNOS, 'ALUNO')
        for tipo, execucao in pessoa['fichas']:
            itens = [dict(nomeExercicio=nome, grupoMuscular=grupo, series=series,
                          repeticoes=repeticoes, cargaSugerida=carga)
                     for nome, grupo, series, repeticoes, carga in EXERCICIOS[tipo]]
            titulo = 'Treino A — membros superiores' if tipo == 'A' else 'Treino B — membros inferiores'
            ficha = api.request('criarFichaTreino', 'POST', dict(
                alunoId=aluno_id, titulo=titulo, objetivo='CONDICIONAMENTO', itens=itens))
            resumo['fichas'] += 1
            if execucao != 'pendente':
                registros = []
                for indice, item in enumerate(ficha['itens']):
                    concluido = execucao == 'concluido' or indice < 2
                    registros.append(dict(itemId=item['id'], concluido=concluido,
                                          cargaUsada=item['cargaSugerida'] if concluido else 0))
                # Usa a sessao do proprio aluno; nao contorna a permissao de execucao.
                # Elisa ainda esta ativa: a inativacao ocorre somente ao final.
                api.request('registrarExecucaoTreino/'+ficha['id'], 'POST', dict(itens=registros), token=token_aluno)
        for mensalidade in pessoa['mensalidades']:
            data = datetime.fromisoformat(mensalidade['vencimento'])
            cobranca = api.request('gerarMensalidade', 'POST', dict(
                alunoId=aluno_id, valor=119.90, dataVencimento=mensalidade['vencimento'],
                descricao=f'Mensalidade de {MESES[data.month-1]}/{data.year} — plano mensal'))
            resumo['mensalidades'] += 1
            if mensalidade['forma']:
                api.request('registrarPagamentoMensalidade/'+cobranca['id'], 'POST',
                            dict(formaPagamento=mensalidade['forma']))
        api.request('atualizarStatusAluno/'+aluno_id, 'PATCH', dict(status=pessoa['status']))
        mostrar('[OK] '+pessoa['nome']+' — '+pessoa['status'])
    return resumo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base-url', default=BASE_GCP, help='URL do frontend; padrão: ambiente GCP.')
    parser.add_argument('--preview', action='store_true', help='Mostra o plano sem autenticar ou gravar dados.')
    args = parser.parse_args()
    hoje = datetime.now(timezone(timedelta(hours=-3))).date()
    alunos = plano(hoje)
    try:
        api = Api(args.base_url)
        print('Destino: '+api.base)
        print('Data de referência: '+hoje.strftime('%d/%m/%Y'))
        if args.preview:
            for aluno in alunos:
                print(f"{aluno['nome']} | {aluno['email']} | {aluno['status']} | "
                      f"{len(aluno['fichas'])} ficha(s) | {len(aluno['mensalidades'])} mensalidade(s)")
            print('Senha dos novos alunos: '+SENHA_ALUNOS)
            print('PRÉVIA CONCLUÍDA — nenhum acesso ao banco ou à API.')
            return 0
        email = input('E-mail da gestão neste ambiente: ').strip()
        senha = getpass.getpass('Senha da gestão: ')
        api.login(email, senha, 'ADMIN')
        senha = None
        resumo = popular(api, alunos)
        print('POPULAÇÃO CONCLUÍDA: '+', '.join(f'{k}={v}' for k, v in resumo.items()))
        print('Senha dos novos alunos: '+SENHA_ALUNOS)
        print('Atualize o navegador para consultar os registros.')
        return 0
    except (Exception, KeyboardInterrupt) as erro:
        print('[FALHOU] '+(str(erro) or 'Operação interrompida.'), file=sys.stderr)
        print('Os registros já criados foram mantidos. E-mails existentes serão preservados numa nova execução; '
              'um cadastro parcialmente criado deve ser conferido e completado pela plataforma.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
