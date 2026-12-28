"""A caixa de mensagens do painel: o que chegou, o que está sendo lido e o que espera o play.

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
from vozes import VOZ_RESERVA


def campo_da_voz(m) -> str:
    """Qual configuração escolhe a voz desta mensagem."""
    if m.tipo == "info" or m.app in ("claude", ""):
        return "voz"
    return "voz_outros" if m.app in NOMES_APPS else "voz_avisos"


def voz_de(m, cfg: dict) -> str:
    """A voz que lê esta mensagem. Avisos de outros programas podem ser particulares: nunca vão para a internet."""
    campo = campo_da_voz(m)
    if campo == "voz_avisos":
        return VOZ_RESERVA if cfg[campo].startswith("edge:") else cfg[campo]
    return cfg["voz"] if cfg[campo] == "igual" else cfg[campo]


NOVA, PARADA, OUVIDA = "nova", "parada", "ouvida"   # parada = a pessoa parou no meio: o ponto fica marcado
MAXIMO = 50
ADIANTAR = 20.0         # segundos antes do fim: já prepara a voz da próxima


@dataclass
class Mensagem:
    id: str
    texto: str
    original: str = ""      # a resposta como a IA escreveu, para ler na tela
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

    @property
    def fracao(self) -> float:
        """Quanto já foi ouvido, de 0 a 1."""
        return min(1.0, self.pos / self.total) if self.total else 0.0


def _parecidas(a: str, b: str) -> bool:
    """A mesma resposta pode vir com a formatação um pouco diferente em cada caminho."""
    return a == b or SequenceMatcher(None, a, b, autojunk=False).ratio() > 0.8


class Caixa:
    """`tocador`: .tocar(ficha, msg, pos) .pausar() .continuar() .parar() .ir_para(seg) .preparar(msg)
    .esquecer(id) .estimar(msg) .mudar_voz(msg) .eventos() -> [(tipo, ficha, valor)]; e .pos, .total, .pausado.
    `vigia`: .pronto, .microfone, .som, .fone (verdadeiro ou falso). `historico`: opcional (historico.py)."""

    def __init__(self, tocador, vigia, relogio=time.time, historico=None) -> None:
        self.tocador, self.vigia, self.relogio, self.historico = tocador, vigia, relogio, historico
        self._ultimo_aviso: dict | None = None
        self.segurar = lambda m: False          # a tela diz se esta linha não pode sumir agora
        self.pedidos_de_tela: list[dict] = []   # janelas que alguém pediu para abrir, consumidas pela tela
        self._cadeia: str | None = None         # a pessoa deu play: as próximas seguem (guarda o motivo daquela hora)
        self._ultima = -1                       # lugar na lista da última lida: a próxima vem depois dela
        self._fim_em = -1e9
        self._som_desde: float | None = None
        self._adiantada = ""
        self._voz_mudou_em: float | None = None
        self._vencido_em = -1e9
        self.msgs: list[Mensagem] = []
        self._avisadas: list[tuple[float, Mensagem]] = []
        self.infos: list[Mensagem] = []       # avisos do próprio app: falam sempre e não entram na lista
        self.atual: Mensagem | None = None
        self.cfg = fala.config()
        self.sinal = fala.sinal()
        self.mudou_em = self.relogio()        # última coisa que merece o painel na tela
        self.mostrar = False                  # pedido de aparecer, consumido pela tela
        self._ficha = 0
        self._mic_antes = self._chamada_antes = self._no_ditado = False
        self._pausa_auto = ""                 # quem pausou sozinho: "microfone" ou "ditado"
        self._publicado = None
        self._relida = 0.0
        self.motivo = ""                      # por que o verde está esperando (vazio se não está)
        self._ditou_em = -1e9
        self._vistas: set[str] = set()
        self._usar_tempos()
        self._recuperar()
        self._programas_desligados()

    # ------------------------------------------------------------------ o que vale agora
    def _ver_motivo(self) -> str:
        self._ditando = fala.ditando()
        if self._ditando:
            self._ditou_em = self.relogio()
        # o microfone demora um instante para fechar depois do ditado
        self._no_ditado = self._ditando or bool(self.vigia.microfone and self.relogio() - self._ditou_em < 4)
        if self.sinal != "verde":
            return ""
        if self._no_ditado:
            return "ditado"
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

    @property
    def paradas(self) -> list[Mensagem]:
        return [m for m in self.msgs if m.estado == PARADA and m is not self.atual]

    def achar(self, id_: str) -> Mensagem | None:
        return next((m for m in self.msgs if m.id == id_), None)

    # ------------------------------------------------------------------ uma volta do laço
    def passo(self) -> None:
        self._reler_config()
        self.motivo = self._ver_motivo()
        self._eventos_do_tocador()
        self._receber()
        self._microfone_ligou()
        if self.motivo == "microfone" and self._cadeia != "microfone":
            self._segurar_fila()  # quem já estava na fila também espera o play, mesmo depois da chamada
        self._som_continuou()
        self._comecar_se_puder()
        self._adiantar_a_proxima()
        self._trocar_voz()
        self._arrumar()
        self._publicar()

    def _reler_config(self, agora: bool = False) -> None:
        if not agora and self.relogio() - self._relida < 1.0:
            return
        self._relida = self.relogio()
        velha, self.cfg = self.cfg, fala.config()
        if self.cfg["programas"] != velha.get("programas"):
            self._programas_desligados()
        if self.cfg["velocidade"] != velha.get("velocidade"):
            self._mudou_velocidade(velha.get("velocidade") or 1.0)
        if any(self.cfg[c] != velha.get(c) for c in ("voz", "voz_outros", "voz_avisos")):
            self._voz_mudou_em = self.relogio()
        if self.cfg["sequencia"] != velha.get("sequencia"):
            if not self.cfg["sequencia"]:
                self._segurar_fila()  # termina esta e para
            elif self.atual and not self.tocador.pausado:
                self._deu_play()
        if any(self.cfg[c] != velha.get(c) for c in ("historico_dias", "historico_avisos")):
            self._vencido_em = self.relogio() - 590  # apaga em 10 segundos: dá tempo de voltar atrás num clique errado
        self._usar_tempos()
        novo = self.cfg["sinal"] if self.cfg["sinal"] in fala.SINAIS else "verde"
        if novo != self.sinal:
            antigo, self.sinal = self.sinal, novo
            self.motivo = self._ver_motivo()
            if novo != "verde":
                self._segurar_fila()  # quem ainda não começou passa a esperar o play
            if antigo == "vermelho" and self.novas:
                self.mostrar = True  # o que ficou guardado no vermelho aparece agora
            if novo == "vermelho" and self.atual and self.atual.tipo != "info":
                self._largar(ouvida=False)

    def _usar_tempos(self) -> None:
        self.vigia.fim_som = max(0.5, self.cfg["fim_som_seg"])
        self.vigia.fim_microfone = max(0.5, self.cfg["fim_microfone_seg"])

    def _segurar_fila(self) -> None:
        self._cadeia = None
        for m in self.msgs:
            m.sozinha = False

    def _receber(self) -> None:
        """Mensagens e comandos, na ordem em que foram mandados ("cale a boca" e depois "diga isto")."""
        for caminho in fala.chegaram():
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
            # um comando esquecido de quando o painel estava fechado não vale mais
            if novo and tipo == "cmd" and self.relogio() - d.get("criado", 0) < 20:
                self.executar(d.get("cmd", ""), d.get("id"), dados=d)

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
        if self._ultimo_aviso and not fala.programa_ligado(self._ultimo_aviso["app"]):
            self._ultimo_aviso = None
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
        # depois do nosso próprio ditado a fila anda sozinha; depois de uma chamada, só com o play. Outro som pode ser
        # só o bipe do programa que terminou: espera um pouco para saber (_som_continuou)
        m.sozinha = self.sinal == "verde" and self.motivo in ("", "ditado", "som") \
            and (self.cfg["sequencia"] or not (self._fila() or self.atual and self.atual.tipo != "info"))
        self.msgs.append(m)
        self._salvar(m)
        for velho in [o for o in self.msgs if o is not self.atual][: max(0, len(self.msgs) - MAXIMO)]:
            self._tirar(velho)
        self.mudou_em = self.relogio()
        if self.sinal != "vermelho":
            self.mostrar = True

    def executar(self, cmd: str, id_: str | None = None, dados: dict | None = None) -> None:
        if cmd in ("pausar", "continuar"):
            if self.atual and id_ in (None, self.atual.id):
                self._pausa_auto = ""
                if cmd == "pausar":
                    self.tocador.pausar()
                else:
                    self.tocador.continuar()
                    self._deu_play()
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
        elif cmd == "todas":
            self.tocar_todas()
        elif cmd == "tela" and dados:
            self.pedidos_de_tela.append(dados)
        elif cmd == "sinal":
            self._reler_config(agora=True)

    # ------------------------------------------------------------------ ações da pessoa
    def play(self, id_: str) -> None:
        """O botão da linha: ouvir, pausar ou continuar."""
        if self.atual and self.atual.id == id_:
            self._pausa_auto = ""
            if self.tocador.pausado:
                self.tocador.continuar()
                self._deu_play()
            else:
                self.tocador.pausar()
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
                self._deu_play()
                return
            # trocou antes de a voz começar: a outra continua esperando a vez, não "parou em 0:00"
            self._largar(ouvida=False, parada=self.tocador.pos >= 1.0)
        self._tocar(m, m.pos if pos is None else pos)
        self._deu_play()

    def _deu_play(self) -> None:
        """No verde, quem dá play numa mensagem ouve as outras que esperam logo em seguida (menos numa chamada)."""
        if self.cfg["sequencia"] and self.sinal == "verde" and self.motivo != "microfone" \
                and self.atual and self.atual.tipo not in ("trecho", "info"):
            self._encadear()

    def _encadear(self) -> None:
        """Depois desta, as que esperam vêm logo em seguida."""
        self._cadeia = self.motivo
        for x in self.novas:
            x.sozinha = True

    def tocar_todas(self) -> None:
        """Lê em seguida tudo o que espera, em qualquer sinal: a pessoa pediu agora."""
        if not self.atual or self.atual.tipo == "info":
            alvo = self._proxima(self.novas)
            if not alvo:
                return
            self.ouvir(alvo.id)
        elif self.tocador.pausado:
            self.play(self.atual.id)
        self._encadear()

    def ler_trecho(self, de: Mensagem, texto: str, original: str = "") -> Mensagem | None:
        """Lê só um pedaço escolhido na janela de texto. Some da lista ao terminar e não vai para o histórico."""
        if not texto.strip():
            return None
        d = {**asdict(de), "tipo": "trecho", "texto": texto, "original": original, "estado": NOVA, "pos": 0.0,
             "total": 0.0, "sozinha": False, "criado": self.relogio(), "erro": "", "turno": "", "marca": ""}
        m = Mensagem.de(d, f"{time.time_ns():020d}-t")
        for velho in [o for o in self.msgs if o.tipo == "trecho"]:
            self.dispensar(velho.id)
        m.total = self.tocador.estimar(m)
        self.msgs.append(m)
        self.ouvir(m.id)
        return m

    def reabrir(self, d: dict) -> Mensagem:
        """Uma mensagem do histórico volta para a lista, para ouvir de novo."""
        m = self.achar(d["id"])
        if m is None:
            m = Mensagem.de({**d, "sozinha": False, "erro": ""}, d["id"])
            if m.estado == OUVIDA:
                m.pos, m.ouvida_em = 0.0, self.relogio()   # senão sairia da lista na mesma hora
            self.msgs.append(m)
            self._salvar(m)
        return m

    def ir_para(self, id_: str, segundos: float) -> None:
        """Clique na linha do tempo."""
        if self.atual and self.atual.id == id_:
            self.tocador.ir_para(segundos)
        else:
            self.ouvir(id_, segundos)

    def saltar(self, id_: str, segundos: float) -> None:
        """Voltar ou avançar um pouco na que está sendo lida. Se ela acabou bem na hora do clique, não faz nada."""
        if self.atual and self.atual.id == id_:
            self.tocador.saltar(segundos)

    def encerrar(self) -> None:
        """Para o que está sendo lido. O resto da lista espera o play, para a pessoa poder falar em paz."""
        self.infos.clear()
        self._segurar_fila()
        if self.atual:
            self._largar(ouvida=self.atual.tipo == "info", parada=True)

    def dispensar(self, id_: str) -> None:
        m = self.achar(id_)
        if m is None:
            return
        if m is self.atual:
            self._largar(ouvida=False, parada=True)
        self._tirar(m)

    def apagar(self, id_: str) -> None:
        """Tira da lista e também do histórico."""
        self.dispensar(id_)
        if self._ultimo_aviso and self._ultimo_aviso["id"] == id_:
            self._ultimo_aviso = None
        ultima = fala.ler_json(fala._arq("ultima.json"))
        if isinstance(ultima, dict) and ultima.get("id") == id_:
            fala.apagar(fala._arq("ultima.json"))
        if self.historico:
            self.historico.apagar(id_)

    def desfazer_apagar(self, d: dict, no_painel: bool) -> None:
        """Volta para onde estava: o painel, ou só o histórico (com as mesmas regras do que ele pode guardar)."""
        if no_painel:
            self.reabrir(d)
        else:
            self._guardar_no_historico(Mensagem.de(d, d["id"]))

    def apagar_historico(self) -> None:
        """Apaga tudo o que ficou guardado. O que ainda espera ser ouvido continua."""
        for m in [x for x in self.msgs if x.estado != NOVA and x is not self.atual]:
            self._tirar(m)
        self._ultimo_aviso = None
        fala.apagar(fala._arq("ultima.json"))
        fala.apagar_textos()
        if self.historico:
            self.historico.apagar_tudo()
        for m in self.msgs:
            self._salvar(m)

    def limpar(self) -> None:
        """Tira do painel as já ouvidas; se não há nenhuma, tira tudo o que não está sendo lido."""
        alvo = [m for m in self.msgs if m.estado == OUVIDA and m is not self.atual] \
            or [m for m in self.msgs if m is not self.atual]
        for m in alvo:
            self._tirar(m)

    def _repetir(self) -> None:
        d = self._ultimo_aviso or fala.ler_json(fala._arq("ultima.json"))
        d = d if isinstance(d, dict) and d.get("texto") else None   # a última lida, que já pode ter saído do painel
        ouvidas = [m for m in self.msgs if m.ouvida_em and m.ouvida_em >= (d or {}).get("ouvida_em", 0.0)]
        if self.atual and self.atual.tipo != "info":
            self.tocador.ir_para(0)
            self.tocador.continuar()
            return
        if ouvidas:
            self.ouvir(max(ouvidas, key=lambda m: m.ouvida_em).id, 0.0)
            return
        if d:
            m = self.reabrir({**d, "estado": OUVIDA})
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
        m = self._proxima(self._fila())
        if m is None:
            self._cadeia = None
            return
        if not self.vigia.pronto:
            return  # ainda não sabemos se há uma chamada: melhor esperar meio segundo do que falar por cima
        if self._no_ditado or self.relogio() - self._fim_em < self.cfg["pausa_entre_seg"]:
            return
        if not self._pode_seguir():
            if self.motivo != "som":   # no som, quem decide é _som_continuou
                self._segurar_fila()
            return
        self._tocar(m, m.pos)

    def _fila(self) -> list[Mensagem]:
        return [m for m in self.msgs if m.sozinha and m.estado == NOVA and m is not self.atual]

    def _proxima(self, fila: list[Mensagem]) -> Mensagem | None:
        """Um pedido da IA passa na frente; senão, a que está logo abaixo da última lida; senão, a mais antiga."""
        if not fila:
            return None
        aviso = next((m for m in fila if m.tipo == "aviso"), None)
        return aviso or next((m for m in fila if self.msgs.index(m) >= self._ultima), None) or fila[0]

    def _pode_seguir(self) -> bool:
        if self._cadeia is not None:
            return self.motivo in ("", self._cadeia)
        return self.sinal_agora == "verde"

    def _som_continuou(self) -> None:
        """Um bipe curto não segura a fila; uma música ou um vídeo, sim (e aí ela espera o play)."""
        agora = self.relogio()
        if self._som_desde is not None and agora - self._som_desde > self.vigia.fim_som + 4 and self._cadeia != "som":
            self._segurar_fila()
        if self.motivo != "som":
            self._som_desde = None
        elif self._som_desde is None:
            self._som_desde = agora

    def _adiantar_a_proxima(self) -> None:
        """Perto do fim, já prepara a voz da próxima: ela começa logo que esta acaba."""
        if not self.atual or self.tocador.pausado or self.tocador.total - self.tocador.pos > ADIANTAR:
            return
        m = self._proxima(self._fila()) if self._pode_seguir() else None
        if m and m.id != self._adiantada:
            self._adiantada = m.id
            self.tocador.preparar(m)

    def _mudou_velocidade(self, antes: float) -> None:
        """Vale na hora, no que está tocando. Nas outras, o tempo e o ponto marcado acompanham."""
        self.tocador.mudar_velocidade(self.cfg["velocidade"])
        razao = antes / self.cfg["velocidade"]
        for m in self.msgs:
            if m is not self.atual:
                m.pos, m.total = m.pos * razao, m.total * razao

    def _trocar_voz(self) -> None:
        """Mudou a voz no meio da leitura: segue do mesmo ponto com a nova."""
        if self._voz_mudou_em is None or self.relogio() - self._voz_mudou_em < 0.5:
            return  # espera a pessoa parar de escolher
        self._voz_mudou_em, self._adiantada = None, ""
        if self.atual:
            self.tocador.mudar_voz(self.atual)
        for m in self.msgs:
            if m is not self.atual:
                frac, m.total = m.fracao, self.tocador.estimar(m)
                m.pos = frac * m.total

    def _tocar(self, m: Mensagem, pos: float) -> None:
        self._ficha += 1
        self.atual = m
        self._ultima = self.msgs.index(m) if m in self.msgs else self._ultima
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
            if m.tipo not in ("notificacao", "trecho"):  # aviso de outro programa pode ser particular: não fica guardado depois de sair
                self._ultimo_aviso = None
                try:
                    fala.gravar_json(fala._arq("ultima.json"), asdict(m))
                except OSError:
                    pass
            elif m.tipo == "notificacao":
                self._ultimo_aviso = asdict(m)   # só na memória, para "repetir" achar o aviso que já saiu do painel

    def _largar(self, ouvida: bool, terminou: bool = False, parada: bool = False) -> None:
        """ouvida: chegou ao fim. parada: a pessoa interrompeu — não conta como ouvida e o ponto fica marcado.
        Nenhuma das duas: volta a esperar (chamada, erro no som)."""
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
        if m.tipo == "trecho":
            self._fim_em = self.relogio()
            self._tirar(m)
            return
        if parada and m.total and m.pos >= m.total - 1.0:
            ouvida, m.pos = True, 0.0   # parou no último segundo: ouviu tudo
        if ouvida:
            m.estado = OUVIDA
        elif parada and m.estado != OUVIDA:
            m.estado = PARADA
        if ouvida or parada:
            fala.guardar_conversa(asdict(m))  # o prazo para responder conta do fim da leitura
        if terminou:
            self._fim_em = self.relogio()
            if not self.cfg["sequencia"] and self._cadeia is None:
                self._segurar_fila()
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
        chamada = bool(self.cfg["esperar_microfone"] and self.vigia.microfone and not self._no_ditado)
        usando = chamada or self._no_ditado
        if chamada and not self._chamada_antes:
            self._segurar_fila()  # em qualquer sinal: o que foi pedido antes da chamada não fala sozinho durante nem depois
        self._chamada_antes = chamada
        if usando and not self._mic_antes and self.atual and self.atual.tipo != "info" and not self.tocador.pausado:
            self.tocador.pausar()
            self._pausa_auto = "microfone"
        self._mic_antes = usando
        if self._pausa_auto and self._no_ditado:
            self._pausa_auto = "ditado"
        elif self._pausa_auto == "ditado" and chamada:
            self._pausa_auto = "microfone"  # o ditado acabou, mas começou uma chamada
        elif self._pausa_auto == "ditado" and self.motivo == "":
            self._pausa_auto = ""
            self.tocador.continuar()

    # ------------------------------------------------------------------ guardar, limpar, publicar
    def _salvar(self, m: Mensagem) -> None:
        if m.tipo == "trecho":
            return
        try:
            fala.gravar_json(fala._arq(f"item-{m.id}.json"), asdict(m))
        except OSError:
            pass
        self._guardar_no_historico(m)

    def _guardar_no_historico(self, m: Mensagem) -> None:
        if self.historico and self.cfg["historico_dias"] != 0 and (m.tipo != "notificacao" or self.cfg["historico_avisos"]):
            try:
                self.historico.guardar(asdict(m))
            except Exception:  # noqa: BLE001 — disco cheio ou arquivo preso: a leitura não pode parar por isso
                pass

    def _tirar(self, m: Mensagem) -> None:
        if m in self.msgs:
            if self.msgs.index(m) < self._ultima:
                self._ultima -= 1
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
        agora, c = self.relogio(), self.cfg
        parada = c["limpar_paradas_min"]
        prazos = {OUVIDA: c["limpar_ouvidas_seg"], PARADA: parada * 60 if parada > 0 else parada}
        for m in [x for x in self.msgs if x is not self.atual]:
            if m.estado == NOVA:
                sai = c["esperar_horas"] >= 0 and agora - max(m.criado, m.ouvida_em) > max(c["esperar_horas"], 1) * 3600
            else:
                # ouvida antes, mas parada no meio (ou com erro) ao ouvir de novo: o ponto fica marcado, como nas paradas
                no_meio = m.estado == PARADA or m.pos >= 1.0 or m.erro
                prazo = prazos[PARADA if no_meio else OUVIDA]
                sai = prazo >= 0 and agora - m.ouvida_em >= max(prazo, 1) and not (m.estado == OUVIDA and self.segurar(m))
            if sai:
                self._tirar(m)
        if self.historico and agora - self._vencido_em > 600:
            self._vencido_em = agora
            try:
                self.historico.vencer(c["historico_dias"], agora)
                if not c["historico_avisos"]:
                    self.historico.apagar_avisos()
            except Exception:  # noqa: BLE001
                pass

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
        """As paradas e as ouvidas estão guardadas em arquivo e voltam quando o painel abrir de novo."""
        return not (self.atual or self.novas or self.infos or self.pedidos_de_tela)
