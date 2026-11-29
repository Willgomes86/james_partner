from __future__ import annotations

import html
import queue
import sys
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QCloseEvent, QFont, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from james_partner.config import Settings
from james_partner.controller import JamesController
from james_partner.events import AnswerMode, EventKind, JamesEvent, JamesMode
from james_partner.memory_dialog import PersonalMemoryDialog
from james_partner.privacy import exclude_window_from_capture
from james_partner.speech import PrivateSpeech


STYLE = """
QWidget {
    background: #0a0d12;
    color: #e8edf5;
    font-family: "Segoe UI";
    font-size: 14px;
}
QFrame#header, QFrame#card, QFrame#keyCard {
    background: #111720;
    border: 1px solid #202b39;
    border-radius: 14px;
}
QLabel#title { font-size: 30px; font-weight: 700; color: #f5f8fc; }
QLabel#subtitle { color: #8e9aae; font-size: 13px; }
QLabel#sectionTitle { font-size: 15px; font-weight: 650; color: #f2f5f9; }
QLabel#modeBadge {
    background: #1a2430;
    color: #9fb0c4;
    border: 1px solid #2b3a4d;
    border-radius: 10px;
    padding: 7px 12px;
    font-weight: 650;
}
QLabel#identityBadge {
    background: #182033;
    color: #9fc3ff;
    border: 1px solid #2b4772;
    border-radius: 10px;
    padding: 7px 12px;
    font-weight: 650;
}
QLabel#status { color: #aab6c7; padding: 2px; }
QLabel#partial { color: #7f8da2; font-style: italic; padding: 8px 4px; }
QLabel#privacy {
    background: #101922;
    color: #8ca2ba;
    border-radius: 8px;
    padding: 8px 12px;
}
QPushButton {
    background: #1d6cf2;
    color: white;
    border: none;
    border-radius: 9px;
    padding: 10px 16px;
    font-weight: 650;
}
QPushButton:hover { background: #3480ff; }
QPushButton:pressed { background: #1559ce; }
QPushButton:disabled { background: #27313e; color: #657286; }
QPushButton#secondary {
    background: #1a222d;
    border: 1px solid #2b394a;
    color: #c8d2df;
}
QPushButton#secondary:hover { background: #222d3a; }
QLineEdit {
    background: #0b1017;
    border: 1px solid #2a394b;
    border-radius: 8px;
    padding: 10px;
    selection-background-color: #1d6cf2;
}
QLineEdit:focus { border-color: #4389f8; }
QComboBox {
    background: #0b1017;
    border: 1px solid #2a394b;
    border-radius: 8px;
    padding: 9px 12px;
    min-width: 240px;
}
QTextBrowser {
    background: #0c1118;
    border: 1px solid #1c2734;
    border-radius: 10px;
    padding: 8px;
}
QProgressBar {
    background: #0c1118;
    border: none;
    border-radius: 3px;
    height: 6px;
    text-align: center;
}
QProgressBar::chunk { background: #21c788; border-radius: 3px; }
"""


MODE_LABELS = {
    JamesMode.STOPPED: "PARADO",
    JamesMode.STANDBY: "EM ESPERA",
    JamesMode.ARMED: "ATIVADO",
    JamesMode.MEETING: "MODO REUNIÃO",
}


class Card(QFrame):
    def __init__(self, title: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(18, 16, 18, 18)
        self.layout.setSpacing(10)
        heading = QLabel(title)
        heading.setObjectName("sectionTitle")
        self.layout.addWidget(heading)


class JamesWindow(QMainWindow):
    def __init__(self, settings: Settings, project_root: Path) -> None:
        super().__init__()
        self.settings = settings
        self.project_root = project_root
        self.controller: JamesController | None = None
        self._answer_history: list[dict[str, str]] = []
        self.setWindowTitle("James — parceiro diário")
        self.setMinimumSize(880, 680)
        self.resize(1040, 780)
        self._build_ui()
        self._create_controller_if_configured()

        self.poll_timer = QTimer(self)
        self.poll_timer.timeout.connect(self._poll_events)
        self.poll_timer.start(80)

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(22, 20, 22, 20)
        root_layout.setSpacing(14)
        self.setCentralWidget(root)

        header = QFrame()
        header.setObjectName("header")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 14, 18, 14)

        monogram = QLabel("J")
        monogram.setAlignment(Qt.AlignmentFlag.AlignCenter)
        monogram.setFixedSize(48, 48)
        monogram.setStyleSheet(
            "background:#1d6cf2;border-radius:24px;color:white;"
            "font-size:24px;font-weight:800;"
        )
        header_layout.addWidget(monogram)

        names = QVBoxLayout()
        names.setSpacing(0)
        title = QLabel("James")
        title.setObjectName("title")
        subtitle = QLabel("seu parceiro diário e copiloto de reuniões")
        subtitle.setObjectName("subtitle")
        names.addWidget(title)
        names.addWidget(subtitle)
        header_layout.addLayout(names)
        header_layout.addStretch(1)

        self.mode_badge = QLabel("PARADO")
        self.mode_badge.setObjectName("modeBadge")
        self.identity_badge = QLabel("NÃO IDENTIFICADO")
        self.identity_badge.setObjectName("identityBadge")
        header_layout.addWidget(self.identity_badge)
        header_layout.addWidget(self.mode_badge)
        root_layout.addWidget(header)

        self.key_card = QFrame()
        self.key_card.setObjectName("keyCard")
        key_layout = QVBoxLayout(self.key_card)
        key_layout.setContentsMargins(18, 14, 18, 16)
        key_title = QLabel("Conectar James à OpenAI")
        key_title.setObjectName("sectionTitle")
        key_help = QLabel(
            "A chave fica protegida no Gerenciador de Credenciais do Windows. "
            "Ela não é salva no repositório."
        )
        key_help.setObjectName("subtitle")
        key_line = QHBoxLayout()
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("sk-...")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_input.returnPressed.connect(self._save_api_key)
        save_key = QPushButton("Salvar chave")
        save_key.clicked.connect(self._save_api_key)
        key_line.addWidget(self.key_input, 1)
        key_line.addWidget(save_key)
        key_layout.addWidget(key_title)
        key_layout.addWidget(key_help)
        key_layout.addLayout(key_line)
        root_layout.addWidget(self.key_card)

        controls = QHBoxLayout()
        controls.setSpacing(10)
        self.start_button = QPushButton("Iniciar James")
        self.start_button.clicked.connect(self._toggle_running)
        self.meeting_button = QPushButton("Iniciar modo reunião")
        self.meeting_button.setObjectName("secondary")
        self.meeting_button.setEnabled(False)
        self.meeting_button.clicked.connect(self._toggle_meeting)
        self.output_button = QPushButton("Resposta: Tela")
        self.output_button.setObjectName("secondary")
        self.output_button.setEnabled(False)
        self.output_button.clicked.connect(self._toggle_answer_mode)
        self.memory_button = QPushButton("Memória pessoal")
        self.memory_button.setObjectName("secondary")
        self.memory_button.setEnabled(False)
        self.memory_button.clicked.connect(self._open_personal_memory)
        self.clear_history_button = QPushButton("Limpar histórico")
        self.clear_history_button.setObjectName("secondary")
        self.clear_history_button.clicked.connect(self._clear_history)
        controls.addWidget(self.start_button)
        controls.addWidget(self.meeting_button)
        controls.addWidget(self.output_button)
        controls.addWidget(self.memory_button)
        controls.addWidget(self.clear_history_button)
        controls.addStretch(1)
        root_layout.addLayout(controls)

        output_row = QHBoxLayout()
        self.output_label = QLabel("Saída privada:")
        self.output_label.setObjectName("subtitle")
        self.private_output = QComboBox()
        self.private_output.setToolTip(
            "Escolha um fone dedicado. O James não usa os alto-falantes no modo privado."
        )
        self._load_private_outputs()
        self.private_output.currentTextChanged.connect(self._select_private_output)
        output_row.addWidget(self.output_label)
        output_row.addWidget(self.private_output)
        output_row.addStretch(1)
        root_layout.addLayout(output_row)

        self.status_label = QLabel("Configure a chave para começar.")
        self.status_label.setObjectName("status")
        root_layout.addWidget(self.status_label)

        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setValue(0)
        self.level.setTextVisible(False)
        root_layout.addWidget(self.level)

        self.privacy_label = QLabel()
        self.privacy_label.setObjectName("privacy")
        self.privacy_label.setWordWrap(True)
        self.privacy_label.setText(
            "🔒 Modo local: áudio, documentação e respostas permanecem neste computador. "
            "Trechos temporários de áudio são apagados após a transcrição."
            if self.settings.uses_local
            else "🔒 O áudio é transmitido para transcrição, mas não é salvo pelo James. "
            "O contexto da reunião existe somente na memória enquanto o app roda."
        )
        root_layout.addWidget(self.privacy_label)

        self.private_notice = QLabel(
            "🔐 Modo privado ativo. Respostas e transcrições estão ocultas; "
            "o James falará somente na saída selecionada."
        )
        self.private_notice.setObjectName("privacy")
        self.private_notice.setWordWrap(True)
        self.private_notice.setVisible(False)
        root_layout.addWidget(self.private_notice)

        content = QHBoxLayout()
        content.setSpacing(14)

        transcript_card = Card("Conversa e transcrição")
        self.transcript_card = transcript_card
        self.transcript_view = QTextBrowser()
        self.transcript_view.setOpenExternalLinks(False)
        self.transcript_view.setPlaceholderText(
            "No modo normal, somente chamadas a “James” aparecem aqui.\n"
            "No modo reunião, a conversa completa aparece em tempo real."
        )
        self.partial_label = QLabel("")
        self.partial_label.setObjectName("partial")
        self.partial_label.setWordWrap(True)
        transcript_card.layout.addWidget(self.transcript_view, 1)
        transcript_card.layout.addWidget(self.partial_label)
        content.addWidget(transcript_card, 1)

        answer_card = Card("Resposta do James")
        self.answer_card = answer_card
        self.question_label = QLabel("Histórico de respostas desta sessão")
        self.question_label.setObjectName("subtitle")
        self.question_label.setWordWrap(True)
        self.answer_view = QTextBrowser()
        self.answer_view.setPlaceholderText(
            "Diga “James” e faça uma pergunta.\n\n"
            "No modo reunião, perguntas são detectadas sem chamar James.\n\n"
            "As respostas permanecerão aqui em ordem cronológica."
        )
        answer_card.layout.addWidget(self.question_label)
        answer_card.layout.addWidget(self.answer_view, 1)
        content.addWidget(answer_card, 1)

        root_layout.addLayout(content, 1)

        self.devices_label = QLabel("Dispositivos: aguardando inicialização")
        self.devices_label.setObjectName("subtitle")
        root_layout.addWidget(self.devices_label)

    def _create_controller_if_configured(self) -> None:
        configured = self.settings.configured
        self.key_card.setVisible(not configured)
        self.start_button.setEnabled(configured)
        if configured:
            self.controller = JamesController(self.settings)
            self.controller.set_private_output(self.private_output.currentText() or None)
            self.output_button.setEnabled(not self.settings.uses_local)
            self.output_button.setToolTip(
                "No modo gratuito atual, as respostas são exibidas na tela."
                if self.settings.uses_local
                else "Alterna entre resposta visual e áudio privado."
            )
            self.private_output.setVisible(not self.settings.uses_local)
            self.output_label.setVisible(not self.settings.uses_local)
            self.memory_button.setEnabled(self.controller.vault.owner_identity is None)
            self._render_output_mode(self.controller.answer_mode)
            self.status_label.setText(
                "Modo local gratuito. Clique em Iniciar James para liberar o microfone."
                if self.settings.uses_local
                else "Pronto. Clique em Iniciar James para liberar o microfone."
            )

    def _save_api_key(self) -> None:
        key = self.key_input.text().strip()
        if not (key.startswith("sk-") and len(key) > 20):
            QMessageBox.warning(
                self, "Chave inválida", "Informe uma chave OpenAI iniciada por sk-."
            )
            return
        try:
            import keyring

            keyring.set_password("James Partner", "openai-api-key", key)
        except Exception as exc:
            QMessageBox.critical(
                self,
                "Não foi possível salvar",
                f"O Gerenciador de Credenciais do Windows retornou: {exc}",
            )
            return

        self.settings = replace(self.settings, api_key=key)
        self.key_input.clear()
        self._create_controller_if_configured()
        self.status_label.setText("Chave salva com segurança. James está pronto.")

    def _toggle_running(self) -> None:
        controller = self.controller
        if controller is None:
            return
        try:
            if controller.mode == JamesMode.STOPPED:
                controller.start()
            else:
                controller.stop()
        except Exception as exc:
            QMessageBox.critical(self, "Não foi possível iniciar", str(exc))

    def _toggle_meeting(self) -> None:
        controller = self.controller
        if controller is None or controller.mode == JamesMode.STOPPED:
            return
        if controller.mode == JamesMode.MEETING:
            controller.exit_meeting()
        else:
            controller.enter_meeting()

    def _toggle_answer_mode(self) -> None:
        controller = self.controller
        if controller is None:
            return
        mode = (
            AnswerMode.PRIVATE_AUDIO
            if controller.answer_mode == AnswerMode.VISUAL
            else AnswerMode.VISUAL
        )
        controller.set_answer_mode(mode)

    def _clear_history(
        self, _checked: bool = False, *, update_status: bool = True
    ) -> None:
        self._answer_history.clear()
        self.transcript_view.clear()
        self.answer_view.clear()
        self.question_label.setText("Histórico de respostas desta sessão")
        if update_status:
            self.status_label.setText("Histórico visual desta sessão limpo.")

    def _render_answer_history(self) -> None:
        entries: list[str] = []
        for item in self._answer_history:
            entries.append(
                '<div style="margin-bottom:14px">'
                f'<span style="color:#6f8096">{html.escape(item["timestamp"])}</span> '
                f'<b style="color:#9fc3ff">{html.escape(item["prefix"])}: '
                f'{html.escape(item["question"])}</b><br>'
                f'<span style="color:#e8edf5">'
                f'{html.escape(item["answer"]).replace(chr(10), "<br>")}</span>'
                "</div>"
            )
        self.answer_view.setHtml("<hr>".join(entries))
        scrollbar = self.answer_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _select_private_output(self, name: str) -> None:
        if self.controller:
            self.controller.set_private_output(name or None)

    def _open_personal_memory(self) -> None:
        if self.controller is None:
            return
        if (
            self.controller.vault.owner_identity is not None
            and not self.controller.identity_claims.allows("memory:manage")
        ):
            QMessageBox.warning(
                self,
                "Memória protegida",
                "Somente o proprietário reconhecido pode abrir a memória pessoal.",
            )
            return
        dialog = PersonalMemoryDialog(
            self.controller.vault,
            self,
            face_service=self.controller.face_service,
        )
        saved = dialog.exec()
        self.memory_button.setEnabled(
            self.controller.identity_claims.allows("memory:manage")
            or self.controller.vault.owner_identity is None
        )
        if saved:
            self.status_label.setText("Memória pessoal atualizada e criptografada.")

    def _load_private_outputs(self) -> None:
        try:
            names = PrivateSpeech.list_output_names()
        except Exception:
            names = []
        self.private_output.addItems(names)
        preferred = self.settings.private_speaker_name or self.settings.speaker_name
        if preferred:
            for index in range(self.private_output.count()):
                if preferred.casefold() in self.private_output.itemText(index).casefold():
                    self.private_output.setCurrentIndex(index)
                    break
        self.private_output.setEnabled(bool(names))

    def _poll_events(self) -> None:
        controller = self.controller
        if controller is None:
            return
        controller.tick()
        for _ in range(100):
            try:
                event = controller.events.get_nowait()
            except queue.Empty:
                break
            self._handle_event(event)

    def _handle_event(self, event: JamesEvent) -> None:
        if event.kind == EventKind.MODE:
            mode = JamesMode(str(event.payload.get("mode", JamesMode.STOPPED.value)))
            self._render_mode(mode)
        elif event.kind == EventKind.STATUS:
            self.status_label.setText(event.text)
        elif event.kind == EventKind.ERROR:
            self.status_label.setText(f"⚠ {event.text}")
        elif event.kind == EventKind.LEVEL:
            db = float(event.payload.get("db", -80.0))
            self.level.setValue(max(0, min(100, int((db + 60.0) / 60.0 * 100))))
        elif event.kind == EventKind.PARTIAL_TRANSCRIPT:
            self.partial_label.setText(event.text)
        elif event.kind == EventKind.TRANSCRIPT:
            timestamp = event.created_at.strftime("%H:%M:%S")
            self.transcript_view.append(
                f'<span style="color:#6f8096">{timestamp}</span> '
                f'<span style="color:#d9e1eb">{html.escape(event.text)}</span>'
            )
        elif event.kind == EventKind.ANSWER_STARTED:
            if event.payload.get("answer_mode") == AnswerMode.PRIVATE_AUDIO.value:
                self._answer_history.clear()
                self.question_label.clear()
                self.answer_view.clear()
                self.status_label.setText("Preparando resposta privada...")
                return
            question = str(event.payload.get("question", ""))
            prefix = "Sugestão proativa" if event.payload.get("proactive") else "Você pediu"
            self.question_label.setText(f"James está pensando · {prefix}: {question}")
        elif event.kind == EventKind.ANSWER:
            timestamp = event.created_at.strftime("%H:%M:%S")
            prefix = (
                "Sugestão proativa"
                if event.payload.get("proactive")
                else "Pergunta"
            )
            self._answer_history.append(
                {
                    "timestamp": timestamp,
                    "prefix": prefix,
                    "question": str(event.payload.get("question", "Pergunta")),
                    "answer": event.text,
                }
            )
            self._render_answer_history()
            self.question_label.setText("Histórico de respostas desta sessão")
        elif event.kind == EventKind.ANSWER_CLEAR:
            self._clear_history(update_status=False)
        elif event.kind == EventKind.OUTPUT_MODE:
            self._render_output_mode(
                AnswerMode(str(event.payload.get("mode", AnswerMode.VISUAL.value)))
            )
        elif event.kind == EventKind.SPEECH_STARTED:
            self.status_label.setText("Falando somente na saída privada...")
        elif event.kind == EventKind.SPEECH_FINISHED:
            self.status_label.setText("Resposta privada concluída.")
        elif event.kind == EventKind.IDENTITY:
            name = str(event.payload.get("name", "Pessoa não identificada"))
            role = str(event.payload.get("role", "anonymous"))
            self._render_identity(name, role)
            self.memory_button.setEnabled(
                bool(event.payload.get("can_manage_memory", False))
            )
        elif event.kind == EventKind.SECURITY_ALERT:
            self.status_label.setText(f"🔐 {event.text}")
        elif event.kind == EventKind.DEVICES:
            microphone = event.payload.get("microphone", "?")
            speaker = event.payload.get("speaker", "?")
            self.devices_label.setText(
                f"Microfone: {microphone}  •  Saída: {speaker}"
            )

    def _render_identity(self, name: str, role: str) -> None:
        labels = {"owner": "PROPRIETÁRIO", "guest": "CONVIDADO", "anonymous": "PÚBLICO"}
        self.identity_badge.setText(f"{name.upper()} · {labels.get(role, role.upper())}")
        colors = {
            "owner": ("#10261f", "#5ce0a4", "#1f5b43"),
            "guest": ("#182033", "#9fc3ff", "#2b4772"),
            "anonymous": ("#2b2220", "#d4a49a", "#62433c"),
        }
        background, color, border = colors.get(role, colors["anonymous"])
        self.identity_badge.setStyleSheet(
            f"background:{background};color:{color};border:1px solid {border};"
            "border-radius:10px;padding:7px 12px;font-weight:650;"
        )

    def _render_output_mode(self, mode: AnswerMode) -> None:
        private = mode == AnswerMode.PRIVATE_AUDIO
        self.output_button.setText("Resposta: Headset" if private else "Resposta: Tela")
        self.answer_card.setVisible(not private)
        self.transcript_card.setVisible(not private)
        self.private_notice.setVisible(private)
        if private:
            self._clear_history(update_status=False)
            self.question_label.clear()

    def _render_mode(self, mode: JamesMode) -> None:
        self.mode_badge.setText(MODE_LABELS[mode])
        self.start_button.setText(
            "Iniciar James" if mode == JamesMode.STOPPED else "Parar James"
        )
        self.meeting_button.setEnabled(mode != JamesMode.STOPPED)
        self.meeting_button.setText(
            "Encerrar modo reunião"
            if mode == JamesMode.MEETING
            else "Iniciar modo reunião"
        )
        badge_colors = {
            JamesMode.STOPPED: ("#1a2430", "#9fb0c4", "#2b3a4d"),
            JamesMode.STANDBY: ("#10261f", "#5ce0a4", "#1f5b43"),
            JamesMode.ARMED: ("#16284a", "#70a9ff", "#285aa9"),
            JamesMode.MEETING: ("#3a1f16", "#ffb27a", "#81462e"),
        }
        background, color, border = badge_colors[mode]
        self.mode_badge.setStyleSheet(
            f"background:{background};color:{color};border:1px solid {border};"
            "border-radius:10px;padding:7px 12px;font-weight:650;"
        )
        if mode == JamesMode.STOPPED:
            self.level.setValue(0)
            self.partial_label.clear()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt API)
        if self.controller:
            self.controller.close()
        event.accept()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt API)
        super().showEvent(event)
        if self.settings.exclude_from_capture:
            QTimer.singleShot(
                0, lambda: exclude_window_from_capture(int(self.winId()), True)
            )


def main() -> int:
    project_root = Path(__file__).resolve().parents[2]
    settings = Settings.load(project_root)
    application = QApplication(sys.argv)
    application.setApplicationName("James Partner")
    application.setOrganizationName("James Partner")
    application.setStyleSheet(STYLE)
    application.setFont(QFont("Segoe UI", 10))
    window = JamesWindow(settings, project_root)
    window.show()
    return application.exec()
