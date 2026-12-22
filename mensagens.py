"""A caixa de mensagens do balãozinho: o que chegou, o que está sendo lido e o que espera o play.

Só regras: não desenha nada e não toca som. O tocador e o vigia (microfone, outro som) vêm de fora,
por isso tudo aqui pode ser testado em silêncio (test_mensagens.py).
"""
from __future__ import annotations

import os
import time
from dataclasses import asdict, dataclass, fields
from difflib import SequenceMatcher

import fala
from respostas import NOMES_APPS, frase_de_fim

NOVA, OUVIDA = "nova", "ouvida"
GUARDAR_HORAS = 24      # uma mensagem que ninguém ouviu some depois disso
MAXIMO = 50


@dataclass
class Mensagem:
    id: str
    texto: str
    tipo: str = "fim"
    app: str = "claude"
    projeto: str = ""
    conversa: str = ""
    sessao: str = ""
    destino: str = ""       # número da conversa no app do Claude, quando o gancho sabe
    turno: str = ""
    nome: str = ""          # como chamar o programa, quando não é uma das IAs
    origem: str = ""        # "notificacao" quando veio do Windows; vazio quando a IA avisou direto
    marca: str = ""         # começo da resposta, para reconhecer a mesma vinda pelos dois caminhos
    criado: float = 0.0
    estado: str = NOVA
    ouvida_em: float = 0.0
    pos: float = 0.0        # onde a leitura parou, em segundos
    total: float = 0.0      # duração (estimada até o áudio ficar pronto)
    sozinha: bool = False   # deve ser lida sem ninguém apertar play
    erro: str = ""

    @classmethod
    def de(cls, d: dict, id_: str) -> "Mensagem":
        nomes = {f.name for f in fields(cls)}
        limpo = {k: v for k, v in d.items() if k in nomes and v is not None}
        return cls(**{**limpo, "id": id_})

    @property
    def nome_app(self) -> str:
        return self.nome or NOMES_APPS.get(self.app, self.app.capitalize() or "App")

    @property
    def titulo(self) -> str:
        return self.conversa or self.projeto or "Sem nome"


def _parecidas(a: str, b: str) -> bool:
    """A mesma resposta pode vir com a formatação um pouco diferente em cada caminho."""
    return a == b or SequenceMatcher(None, a, b, autojunk=False).ratio() > 0.8


class Caixa:
    """`tocador`: .tocar(ficha, msg, pos) .pausar() .continuar() .parar() .ir_para(seg) .preparar(msg)
    .esquecer(id) .estimar(msg) .eventos() -> [(tipo, ficha, valor)]; e .pos, .total, .pausado.
    `vigia`: .pronto, .microfone, .som, .fone (verdadeiro ou falso)."""

    def __init__(self, tocador, vigia, relogio=time.time) -> None:
        self.tocador, self.vigia, self.relogio = tocador, vigia, relogio
        self.msgs: list[Mensagem] = []
        self._avisadas: list[tuple[float, Mensagem]] = []
        self.infos: list[Mensagem] = []       # avisos do próprio app: falam sempre e não entram na lista
        self.atual: Mensagem | None = None
        self.cfg = fala.config()
        self.sinal = fala.sinal()
        self.mudou_em = self.relogio()        # última coisa que merece o balãozinho na tela
        self.mostrar = False                  # pedido de aparecer, consumido pela tela
        self._ficha = 0
        self._mic_antes = False
        self._pausa_auto = ""                 # quem pausou sozinho: "microfone" ou "ditado"
        self._publicado = None
        self._relida = 0.0
        self.motivo = ""                      # por que o verde está esperando (vazio se não está)
        self._ditou_em = -1e9
        self._vistas: set[str] = set()
        self._recuperar()
        self._programas_desligados()

    # ------------------------------------------------------------------ o que vale agora
    def _ver_motivo(self) -> str:
        self._ditando = fala.ditando()
        if self._ditando:
            self._ditou_em = self.relogio()
        if self.sinal != "verde":
            return ""
        if self._ditando or (self.vigia.microfone and self.relogio() - self._ditou_em < 4):
            return "ditado"  # o microfone demora um instante para fechar depois do ditado
        if self.cfg["esperar_microfone"] and self.vigia.microfone:
            return "microfone"
        if self.cfg["esperar_som"] and self.vigia.som:
            return "som"
        if not self.cfg["ler_sem_fone"] and not self.vigia.fone:
            return "fone"
        return ""

    @property
    def sinal_agora(self) -> str:
        return "amarelo" if self.motivo else self.sinal

    @property
    def novas(self) -> list[Mensagem]:
        return [m for m in self.msgs if m.estado == NOVA and m is not self.atual]

    def achar(self, id_: str) -> Mensagem | None:
        return next((m for m in self.msgs if m.id == id_), None)

    # ------------------------------------------------------------------ uma volta do laço
    def passo(self) -> None:
        self._reler_config()
        self.motivo = self._ver_motivo()
        self._eventos_do_tocador()
        self._receber()
        self._microfone_ligou()
        if self.motivo == "microfone":
            for m in self.msgs:
                m.sozinha = False  # quem já estava na fila também espera o play, mesmo depois da chamada
        self._comecar_se_puder()
        self._arrumar()
        self._publicar()

    def _reler_config(self, agora: bool = False) -> None:
        if not agora and self.relogio() - self._relida < 1.0:
            return
        self._relida = self.relogio()
        antes, self.cfg = self.cfg.get("programas"), fala.config()
        if self.cfg["programas"] != antes:
            self._programas_desligados()
        novo = self.cfg["sinal"] if self.cfg["sinal"] in fala.SINAIS else "verde"
        if novo != self.sinal:
            antigo, self.sinal = self.sinal, novo
            self.motivo = self._ver_motivo()
            if novo != "verde":
                for m in self.msgs:
                    m.sozinha = False  # quem ainda não começou passa a esperar o play
            if antigo == "vermelho" and self.novas:
                self.mostrar = True  # o que ficou guardado no vermelho aparece agora
            if novo == "vermelho" and self.atual and self.atual.tipo != "info":
                self._largar(ouvida=False)

    def _receber(self) -> None:
        """Mensagens e comandos, na ordem em que foram mandados ("cale a boca" e depois "diga isto")."""
        for caminho in sorted(fala.arquivos("fila") + fala.arquivos("cmd"),
                              key=lambda c: os.path.basename(c).split("-", 1)[1]):
            tipo, id_ = os.path.basename(caminho)[:-len(".json")].split("-", 1)
            d = fala.ler_json(caminho)
            # Guarda primeiro, apaga depois: se o programa cair no meio, a mensagem não se perde; e se o
            # arquivo não puder ser apagado agora (alguém está lendo), ele não vale duas vezes.
            novo = id_ not in self._vistas and isinstance(d, dict)
            if novo:
                self._vistas.add(id_)
            if novo and tipo == "fila" and str(d.get("texto") or "").strip():
                self.chegou(Mensagem.de(d, id_))
            fala.apagar(caminho)
            # um comando esquecido de quando o balãozinho estava fechado não vale mais
            if novo and tipo == "cmd" and self.relogio() - d.get("criado", 0) < 20:
                self.executar(d.get("cmd", ""), d.get("id"))

    def _repetida(self, m: Mensagem) -> bool:
        """O Codex e o Antigravity podem avisar direto E pela notificação do Windows: a resposta entra uma vez só."""
        if m.app not in NOMES_APPS or m.tipo != "fim":
            return False
        agora = self.relogio()
        self._avisadas = [a for a in self._avisadas if agora - a[0] < 120]
        for a in self._avisadas:
            quando, o = a
            if o.app != m.app or o.origem == m.origem or (m.sessao and o.sessao and m.sessao != o.sessao):
                continue
            if m.marca and o.marca:
                if not _parecidas(m.marca, o.marca):
                    continue  # duas respostas de verdade: entram as duas
            elif agora - quando >= 20 or (not (m.sessao and o.sessao) and m.conversa and o.conversa
                                          and m.conversa != o.conversa):
                continue
            self._avisadas.remove(a)  # cada par só vale uma vez: a próxima resposta é outra
            if not m.marca or o.marca:
                return True
            # a primeira só dizia "terminou" e esta traz a resposta: ela entra, e a primeira sai se ainda espera
            if o in self.msgs and o is not self.atual and o.estado == NOVA:
                self._tirar(o)
            return False
        self._avisadas.append((agora, m))
        return False

    def _programas_desligados(self) -> None:
        """Desligou um programa: os avisos dele saem na hora; as respostas das IAs ficam, mas não falam sozinhas."""
        for m in list(self.msgs):
            if fala.programa_ligado(m.app):
                continue
            m.sozinha = False
            if m.tipo == "notificacao":
                self.dispensar(m.id)

    def chegou(self, m: Mensagem) -> None:
        if m.tipo == "info":
            self.infos.append(m)
            return
        if m.tipo == "notificacao" and not fala.programa_ligado(m.app):
            return  # foi desligado enquanto o aviso estava a caminho
        m.criado = m.criado or self.relogio()
        if m.turno and any(o.turno == m.turno and o.app == m.app and o.sessao == m.sessao and o.tipo == m.tipo
                           for o in self.msgs):
            return  # o mesmo aviso chegou duas vezes
        if self._repetida(m):
            return
        if m.tipo == "fim":
            # a conversa andou: o pedido de permissão dela já foi resolvido
            for velho in [o for o in self.msgs if o.tipo == "aviso" and o.sessao and o.sessao == m.sessao
                          and o is not self.atual]:
                self._tirar(velho)
            if self.cfg["conteudo"] == "curta" and (m.projeto or m.app != "claude"):
                m.texto = frase_de_fim(m.app, m.projeto)
        m.total = m.total or self.tocador.estimar(m)
        # depois do nosso próprio ditado a fila anda sozinha; depois de uma chamada, só com o play
        m.sozinha = self.sinal == "verde" and self.motivo in ("", "ditado")
        self.msgs.append(m)
        self._salvar(m)
        for velho in [o for o in self.msgs if o is not self.atual][: max(0, len(self.msgs) - MAXIMO)]:
            self._tirar(velho)
        self.mudou_em = self.relogio()
        if self.sinal != "vermelho":
            self.mostrar = True

    def executar(self, cmd: str, id_: str | None = None, valor: float = 0.0) -> None:
        if cmd in ("pausar", "continuar"):
            if self.atual and id_ in (None, self.atual.id):
                self._pausa_auto = ""
                self.tocador.pausar() if cmd == "pausar" else self.tocador.continuar()
            elif cmd == "pausar" and id_ is None:
                for m in self.msgs:      # apertou antes de a leitura começar: ela espera o play
                    m.sozinha = False
        elif cmd == "calar_aviso":
            self.infos.clear()
            if self.atual and self.atual.tipo == "info":
                self._largar(ouvida=True)
        elif cmd == "encerrar":
            self.encerrar()
        elif cmd == "ouvir":
            alvo = next((m for m in self.novas if m.tipo == "aviso"), None) or next(iter(self.novas), None)
            if alvo:
                self.ouvir(alvo.id)
        elif cmd == "repetir":
            self._repetir()
        elif cmd == "mostrar":
            self.mostrar, self.mudou_em = True, self.relogio()
        elif cmd == "sinal":
            self._reler_config(agora=True)

    # ------------------------------------------------------------------ ações da pessoa
    def play(self, id_: str) -> None:
        """O botão da linha: ouvir, pausar ou continuar."""
        if self.atual and self.atual.id == id_:
            self._pausa_auto = ""
            self.tocador.continuar() if self.tocador.pausado else self.tocador.pausar()
        else:
            self.ouvir(id_)

    def ouvir(self, id_: str, pos: float | None = None) -> None:
        m = self.achar(id_)
        if m is None:
            return
        if self.atual:
            if self.atual is m:
                self._pausa_auto = ""
                if pos is not None:
                    self.tocador.ir_para(pos)
                self.tocador.continuar()
                return
            self._largar(ouvida=False)
        self._tocar(m, m.pos if pos is None else pos)

    def ir_para(self, id_: str, segundos: float) -> None:
        """Clique na linha do tempo."""
        if self.atual and self.atual.id == id_:
            self.tocador.ir_para(segundos)
        else:
            self.ouvir(id_, segundos)

    def encerrar(self) -> None:
        """Para o que está sendo lido. O resto da lista espera o play, para a pessoa poder falar em paz."""
        self.infos.clear()
        for m in self.msgs:
            m.sozinha = False
        if self.atual:
            self._largar(ouvida=True)

    def dispensar(self, id_: str) -> None:
        m = self.achar(id_)
        if m is None:
            return
        if m is self.atual:
            self._largar(ouvida=True)
        self._tirar(m)

    def limpar(self) -> None:
        """Tira as já ouvidas; se não há nenhuma, tira tudo o que não está sendo lido."""
        alvo = [m for m in self.msgs if m.estado == OUVIDA and m is not self.atual] \
            or [m for m in self.msgs if m is not self.atual]
        for m in alvo:
            self._tirar(m)

    def _repetir(self) -> None:
        ouvidas = [m for m in self.msgs if m.ouvida_em]
        if self.atual and self.atual.tipo != "info":
            self.tocador.ir_para(0)
            self.tocador.continuar()
            return
        if ouvidas:
            self.ouvir(max(ouvidas, key=lambda m: m.ouvida_em).id, 0.0)
            return
        d = fala.ler_json(fala._arq("ultima.json"))
        if isinstance(d, dict) and d.get("texto"):
            m = Mensagem.de({**d, "estado": NOVA, "pos": 0.0, "sozinha": False}, f"{time.time_ns():020d}-r")
            m.criado = self.relogio()
            self.msgs.append(m)
            self._salvar(m)
            self.mostrar = True
            self.ouvir(m.id, 0.0)

    # ------------------------------------------------------------------ tocar e largar
    def _comecar_se_puder(self) -> None:
        if (self.atual and self._pausa_auto == "microfone" and not self._mic_antes and self.motivo == ""
                and self.tocador.pausado and (self.infos or any(m.sozinha for m in self.msgs))):
            self._largar(ouvida=False)  # parou por causa de uma chamada que já acabou: não segura as novas
        if self.atual:
            return
        if self.infos:
            self._tocar(self.infos.pop(0), 0.0)
            return
        fila = [m for m in self.msgs if m.sozinha and m.estado == NOVA]
        if not fila:
            return
        m = next((x for x in fila if x.tipo == "aviso"), fila[0])
        if not self.vigia.pronto:
            return  # ainda não sabemos se há uma chamada: melhor esperar meio segundo do que falar por cima
        if self.motivo == "ditado":
            return
        if self.sinal_agora != "verde":
            for x in fila:
                x.sozinha = False
            return
        self._tocar(m, m.pos)

    def _tocar(self, m: Mensagem, pos: float) -> None:
        self._ficha += 1
        self.atual = m
        m.erro, m.sozinha, self._pausa_auto = "", False, ""
        if m.total and pos >= m.total - 0.5:
            pos = 0.0
        m.pos = pos
        self.tocador.tocar(self._ficha, m, pos)
        self.mudou_em = self.relogio()
        if m.tipo != "info":
            if self.sinal != "vermelho":
                self.mostrar = True
            m.ouvida_em = self.relogio()
            fala.guardar_conversa(asdict(m))
            if m.tipo != "notificacao":  # aviso de outro programa pode ser particular: não fica guardado depois de sair
                try:
                    fala.gravar_json(fala._arq("ultima.json"), asdict(m))
                except OSError:
                    pass

    def _largar(self, ouvida: bool, terminou: bool = False) -> None:
        m, self.atual = self.atual, None
        self._ficha += 1  # eventos atrasados desta leitura não valem mais
        self._pausa_auto = ""
        m.pos = 0.0 if terminou else self.tocador.pos
        m.total = self.tocador.total or m.total
        if not terminou:
            self.tocador.parar()
        self.mudou_em = self.relogio()
        if m.tipo == "info":
            self.tocador.esquecer(m.id)  # o áudio não fica guardado (pode ser o texto que a pessoa ditou)
            return
        if ouvida:
            m.estado = OUVIDA
            fala.guardar_conversa(asdict(m))  # o prazo para responder conta do fim da leitura
        m.ouvida_em = self.relogio()
        self._salvar(m)

    def _eventos_do_tocador(self) -> None:
        for tipo, ficha, valor in self.tocador.eventos():
            if ficha != self._ficha or not self.atual:
                continue
            m = self.atual
            if tipo == "fim":
                self._largar(ouvida=True, terminou=True)
            elif tipo == "erro":
                m.erro = str(valor)
                self._largar(ouvida=False)  # nada se perde: volta a esperar o play

    def _microfone_ligou(self) -> None:
        """Começou uma chamada ou um ditado no meio da leitura: pausa uma vez. Se a pessoa der play, vale o play.
        Depois do nosso ditado a leitura continua sozinha; depois de uma chamada, espera o play."""
        usando = bool(self.cfg["esperar_microfone"] and self.vigia.microfone or self._ditando)
        if usando and not self._mic_antes and self.atual and self.atual.tipo != "info" and not self.tocador.pausado:
            self.tocador.pausar()
            self._pausa_auto = "microfone"
        self._mic_antes = usando
        if self._pausa_auto and self._ditando:
            self._pausa_auto = "ditado"
        elif self._pausa_auto == "ditado" and self.motivo == "microfone":
            self._pausa_auto = "microfone"  # o ditado acabou, mas começou uma chamada
        elif self._pausa_auto == "ditado" and self.motivo == "":
            self._pausa_auto = ""
            self.tocador.continuar()

    # ------------------------------------------------------------------ guardar, limpar, publicar
    def _salvar(self, m: Mensagem) -> None:
        try:
            fala.gravar_json(fala._arq(f"item-{m.id}.json"), asdict(m))
        except OSError:
            pass

    def _tirar(self, m: Mensagem) -> None:
        if m in self.msgs:
            self.msgs.remove(m)
        fala.apagar(fala._arq(f"item-{m.id}.json"))
        self.tocador.esquecer(m.id)

    def _recuperar(self) -> None:
        """Mensagens de antes (computador desligou, programa caiu): voltam para a lista, esperando o play."""
        for caminho in fala.arquivos("item"):
            d = fala.ler_json(caminho)
            if not isinstance(d, dict) or not d.get("texto"):
                fala.apagar(caminho)
                continue
            m = Mensagem.de(d, os.path.basename(caminho)[len("item-"):-len(".json")])
            m.sozinha = False
            self._vistas.add(m.id)
            self.msgs.append(m)
        self._arrumar()  # as vencidas saem antes, para o balão não abrir vazio
        if self.novas and self.sinal != "vermelho":
            self.mostrar = True  # senão ficariam escondidas até chegar outra

    def _arrumar(self) -> None:
        agora, minutos = self.relogio(), self.cfg["limpar_ouvidas_min"]
        for m in [x for x in self.msgs if x is not self.atual]:
            velha = agora - m.criado > GUARDAR_HORAS * 3600 and agora - m.ouvida_em > 3600
            ja_foi = m.estado == OUVIDA and minutos >= 0 and agora - m.ouvida_em >= max(minutos * 60, 4)
            if velha or ja_foi:
                self._tirar(m)

    def _publicar(self) -> None:
        """Conta aos outros programas (botões do fone, ícone) o que está acontecendo. Só quando muda."""
        e = {"lendo": self.atual.id if self.atual else None, "tipo": self.atual.tipo if self.atual else None,
             "pausado": bool(self.atual and self.tocador.pausado),
             "esperando": len(self.novas), "sinal": self.sinal_agora, "motivo": self.motivo,
             "som": bool(self.vigia.som)}
        if e != self._publicado:
            try:
                fala.gravar_json(fala._arq("estado.json"), e)
                self._publicado = e
            except OSError:
                pass

    @property
    def nada_a_fazer(self) -> bool:
        return not (self.atual or self.msgs or self.infos or fala.arquivos("fila") or fala.arquivos("cmd"))
