"""Cenarios de negocio da populacao, sem escrever no banco local nem no GCP."""
import copy
from datetime import date
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('popular', Path(__file__).with_name('Popular-Demonstracao.py'))
popular = importlib.util.module_from_spec(spec)
spec.loader.exec_module(popular)


class FakeApi:
    def __init__(self):
        self.alunos, self.fichas, self.cobrancas, self.gravacoes = {}, {}, {}, []

    def login(self, email, senha, perfil):
        aluno = next(a for a in self.alunos.values() if a['email'] == email)
        assert senha == aluno['senha'] == 'senha123'
        assert perfil == 'ALUNO'
        return 'aluno:'+aluno['id']

    def request(self, rota, metodo='GET', dados=None, token=None):
        if rota == 'listarAlunos':
            return copy.deepcopy(list(self.alunos.values()))
        self.gravacoes.append((rota, metodo, copy.deepcopy(dados)))
        if rota == 'cadastrarAluno':
            aluno_id = 'aluno-'+str(len(self.alunos)+1)
            self.alunos[aluno_id] = dict(dados, id=aluno_id, status='ATIVO')
            return copy.deepcopy(self.alunos[aluno_id])
        if rota == 'criarFichaTreino':
            ficha_id = 'ficha-'+str(len(self.fichas)+1)
            itens = [dict(item, id=f'{ficha_id}-{i}', concluido=False, cargaUsada=0)
                     for i, item in enumerate(dados['itens'])]
            self.fichas[ficha_id] = dict(dados, id=ficha_id, itens=itens)
            return copy.deepcopy(self.fichas[ficha_id])
        if rota.startswith('registrarExecucaoTreino/'):
            ficha = self.fichas[rota.split('/')[-1]]
            assert token == 'aluno:'+ficha['alunoId'], 'Execucao deve usar o login do dono da ficha'
            assert self.alunos[ficha['alunoId']]['status'] != 'INATIVO', 'Inativo nao pode executar'
            por_id = {item['id']: item for item in ficha['itens']}
            for item in dados['itens']:
                por_id[item['itemId']].update(item)
            return copy.deepcopy(ficha)
        if rota == 'gerarMensalidade':
            cobranca_id = 'mensalidade-'+str(len(self.cobrancas)+1)
            self.cobrancas[cobranca_id] = dict(dados, id=cobranca_id, status='PENDENTE')
            return copy.deepcopy(self.cobrancas[cobranca_id])
        if rota.startswith('registrarPagamentoMensalidade/'):
            cobranca = self.cobrancas[rota.split('/')[-1]]
            cobranca.update(status='PAGO', formaPagamento=dados['formaPagamento'])
            return copy.deepcopy(cobranca)
        if rota.startswith('atualizarStatusAluno/'):
            aluno = self.alunos[rota.split('/')[-1]]
            aluno['status'] = dados['status']
            return copy.deepcopy(aluno)
        raise AssertionError('Rota inesperada: '+rota)


class PopularDemonstracaoTest(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi()
        self.plano = popular.plano(date(2026, 12, 1))

    def executar(self):
        return popular.popular(self.api, self.plano, mostrar=lambda mensagem: None)

    def test_registros_financeiros_coerentes_com_os_seis_status(self):
        resumo = self.executar()
        self.assertEqual(resumo, dict(alunos=6, fichas=8, mensalidades=8, preservados=0))
        for aluno in self.api.alunos.values():
            vencidas = [m for m in self.api.cobrancas.values() if m['alunoId'] == aluno['id']
                        and m['status'] != 'PAGO' and m['dataVencimento'] < '2026-12-01']
            if aluno['status'] == 'ATIVO':
                self.assertEqual(vencidas, [])
            elif aluno['status'] == 'INADIMPLENTE':
                self.assertGreater(len(vencidas), 0)
            self.assertEqual(aluno['senha'], 'senha123')
        diego = next(a for a in self.api.alunos.values() if a['nome'] == 'Diego Santos')
        self.assertEqual(sum(m['alunoId'] == diego['id'] and m['status'] != 'PAGO'
                             for m in self.api.cobrancas.values()), 2)

    def test_execucoes_usam_o_aluno_e_preservam_inativo_ao_final(self):
        self.executar()
        for nome, quantidades in [('Ana Martins', [4, 0]), ('Bruno Oliveira', [2]), ('Elisa Costa', [4])]:
            aluno = next(a for a in self.api.alunos.values() if a['nome'] == nome)
            fichas = [f for f in self.api.fichas.values() if f['alunoId'] == aluno['id']]
            self.assertEqual([sum(i['concluido'] for i in f['itens']) for f in fichas], quantidades)
        elisa = next(a for a in self.api.alunos.values() if a['nome'] == 'Elisa Costa')
        self.assertEqual(elisa['status'], 'INATIVO')
        self.assertEqual(sum(len(f['itens']) for f in self.api.fichas.values()), 36)

    def test_repetir_nao_duplica_nem_desfaz_alteracoes_do_usuario(self):
        self.executar()
        aluno = next(iter(self.api.alunos.values()))
        aluno.update(senha='senha-alterada', status='INATIVO')
        snapshot = copy.deepcopy((self.api.alunos, self.api.fichas, self.api.cobrancas))
        self.api.gravacoes.clear()
        resumo = self.executar()
        self.assertEqual(resumo, dict(alunos=0, fichas=0, mensalidades=0, preservados=6))
        self.assertEqual(self.api.gravacoes, [])
        self.assertEqual((self.api.alunos, self.api.fichas, self.api.cobrancas), snapshot)

    def test_cpf_possui_digitos_validos_e_nao_repete(self):
        ocupados = set()
        for _ in range(12):
            cpf = popular.gerar_cpf(ocupados)
            numeros = list(map(int, cpf))
            for tamanho in (9, 10):
                resto = sum(numeros[i]*(tamanho+1-i) for i in range(tamanho)) % 11
                self.assertEqual(numeros[tamanho], 0 if resto < 2 else 11-resto)
        self.assertEqual(len(ocupados), 12)

    def test_impede_enviar_credenciais_por_http_para_servidor_remoto(self):
        with self.assertRaises(ValueError):
            popular.Api('http://servidor.example.com')
        self.assertEqual(popular.Api('http://localhost:8081/').base, 'http://localhost:8081')


if __name__ == '__main__':
    unittest.main()
