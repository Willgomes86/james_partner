from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from james_partner.personal_memory import PersonalVault


class PersonalMemoryDialog(QDialog):
    def __init__(self, vault: PersonalVault, parent=None, *, face_service=None) -> None:
        super().__init__(parent)
        self.vault = vault
        self.face_service = face_service
        self.setWindowTitle("Memória pessoal do James")
        self.setMinimumSize(700, 610)
        self.resize(780, 690)

        layout = QVBoxLayout(self)
        intro = QLabel(
            "Estes dados ficam criptografados neste computador. O James envia ao "
            "modelo somente os campos e trechos relevantes para cada pergunta."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        tabs = QTabWidget()
        tabs.addTab(self._profile_tab(), "Perfil")
        tabs.addTab(self._career_tab(), "Carreira e salário")
        tabs.addTab(self._documents_tab(), "Documentos")
        tabs.addTab(self._projects_tab(), "Projetos")
        tabs.addTab(self._people_tab(), "Pessoas")
        tabs.addTab(self._security_tab(), "Auditoria")
        layout.addWidget(tabs, 1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = QPushButton("Fechar")
        cancel.setObjectName("secondary")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Salvar perfil")
        save.clicked.connect(self._save)
        actions.addWidget(cancel)
        actions.addWidget(save)
        layout.addLayout(actions)

    def _profile_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        profile = self.vault.profile
        self.full_name = QLineEdit(profile.full_name)
        self.professional_title = QLineEdit(profile.professional_title)
        self.location = QLineEdit(profile.location)
        self.linkedin_url = QLineEdit(profile.linkedin_url)
        self.desired_roles = QLineEdit(profile.desired_roles)
        self.skills = QTextEdit(profile.skills)
        self.skills.setMaximumHeight(100)
        self.work_preferences = QTextEdit(profile.work_preferences)
        self.work_preferences.setMaximumHeight(90)
        form.addRow("Nome completo", self.full_name)
        form.addRow("Título profissional", self.professional_title)
        form.addRow("Localização", self.location)
        form.addRow("URL do LinkedIn", self.linkedin_url)
        form.addRow("Cargos desejados", self.desired_roles)
        form.addRow("Competências", self.skills)
        form.addRow("Preferências de trabalho", self.work_preferences)
        return page

    def _career_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        profile = self.vault.profile
        self.salary_floor = QLineEdit(profile.salary_floor)
        self.salary_target = QLineEdit(profile.salary_target)
        self.salary_currency = QLineEdit(profile.salary_currency)
        self.vacancy_text = QTextEdit(profile.vacancy_text)
        self.vacancy_text.setPlaceholderText(
            "Cole aqui a descrição completa da vaga que está analisando."
        )
        self.personal_notes = QTextEdit(profile.personal_notes)
        self.personal_notes.setPlaceholderText(
            "Objetivos, histórico, restrições e fatos que o James deve conhecer."
        )
        form.addRow("Piso aceitável", self.salary_floor)
        form.addRow("Pretensão atual", self.salary_target)
        form.addRow("Moeda", self.salary_currency)
        form.addRow("Vaga em análise", self.vacancy_text)
        form.addRow("Notas pessoais", self.personal_notes)
        return page

    def _documents_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        help_text = QLabel(
            "Importe currículo em PDF/DOCX e o PDF do perfil ou ZIP oficial de "
            "exportação do LinkedIn. Nenhuma senha do LinkedIn é solicitada."
        )
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        buttons = QHBoxLayout()
        resume = QPushButton("Importar currículo")
        resume.clicked.connect(lambda: self._import_document("currículo"))
        linkedin = QPushButton("Importar LinkedIn")
        linkedin.setObjectName("secondary")
        linkedin.clicked.connect(lambda: self._import_document("LinkedIn"))
        buttons.addWidget(resume)
        buttons.addWidget(linkedin)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.document_list = QListWidget()
        layout.addWidget(self.document_list, 1)
        remove = QPushButton("Remover selecionado")
        remove.setObjectName("secondary")
        remove.clicked.connect(self._remove_document)
        layout.addWidget(remove, alignment=Qt.AlignmentFlag.AlignRight)
        self._refresh_documents()
        return page

    def _projects_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        help_text = QLabel(
            "O James indexa diretamente código-fonte, imports, classes, funções, rotas e "
            "configurações — mesmo quando não existe README. .env, credenciais, chaves, "
            "dependências e ambientes virtuais são ignorados. O índice fica criptografado."
        )
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        buttons = QHBoxLayout()
        add_project = QPushButton("Adicionar projeto")
        add_project.clicked.connect(self._index_project)
        add_root = QPushButton("Indexar pasta de projetos")
        add_root.setObjectName("secondary")
        add_root.clicked.connect(self._index_projects_root)
        buttons.addWidget(add_project)
        buttons.addWidget(add_root)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.project_list = QListWidget()
        layout.addWidget(self.project_list, 1)
        actions = QHBoxLayout()
        refresh = QPushButton("Atualizar índice")
        refresh.setObjectName("secondary")
        refresh.clicked.connect(self._refresh_selected_project)
        remove = QPushButton("Remover projeto")
        remove.setObjectName("secondary")
        remove.clicked.connect(self._remove_project)
        actions.addStretch(1)
        actions.addWidget(refresh)
        actions.addWidget(remove)
        layout.addLayout(actions)
        self._refresh_projects()
        return page

    def _people_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        help_text = QLabel(
            "Cadastre uma vez cada pessoa diante da webcam. Somente vetores faciais "
            "criptografados são armazenados; fotos e frames são descartados. O primeiro "
            "cadastro deve ser o proprietário do James."
        )
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        buttons = QHBoxLayout()
        self.add_owner_button = QPushButton("Cadastrar proprietário")
        self.add_owner_button.clicked.connect(lambda: self._enroll_person("owner"))
        self.add_owner_button.setEnabled(self.vault.owner_identity is None)
        add_guest = QPushButton("Cadastrar convidado")
        add_guest.setObjectName("secondary")
        add_guest.clicked.connect(lambda: self._enroll_person("guest"))
        buttons.addWidget(self.add_owner_button)
        buttons.addWidget(add_guest)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        self.people_list = QListWidget()
        layout.addWidget(self.people_list, 1)
        actions = QHBoxLayout()
        recapture = QPushButton("Recapturar rosto")
        recapture.setObjectName("secondary")
        recapture.clicked.connect(self._reenroll_person)
        remove = QPushButton("Remover pessoa")
        remove.setObjectName("secondary")
        remove.clicked.connect(self._remove_person)
        actions.addStretch(1)
        actions.addWidget(recapture)
        actions.addWidget(remove)
        layout.addLayout(actions)
        self._refresh_people()
        return page

    def _security_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        help_text = QLabel(
            "Registro criptografado e exclusivo do proprietário. Mostra tentativas de "
            "acesso aos seus dados bloqueadas pelo James."
        )
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        self.security_list = QListWidget()
        layout.addWidget(self.security_list, 1)
        self._refresh_security()
        return page

    def _save(self) -> None:
        self.vault.update_profile(
            full_name=self.full_name.text(),
            professional_title=self.professional_title.text(),
            location=self.location.text(),
            linkedin_url=self.linkedin_url.text(),
            desired_roles=self.desired_roles.text(),
            skills=self.skills.toPlainText(),
            work_preferences=self.work_preferences.toPlainText(),
            salary_floor=self.salary_floor.text(),
            salary_target=self.salary_target.text(),
            salary_currency=self.salary_currency.text(),
            vacancy_text=self.vacancy_text.toPlainText(),
            personal_notes=self.personal_notes.toPlainText(),
        )
        self.accept()

    def _import_document(self, kind: str) -> None:
        filters = (
            "Arquivos compatíveis (*.pdf *.docx *.txt *.md *.csv *.json *.zip);;"
            "Todos os arquivos (*)"
        )
        filename, _ = QFileDialog.getOpenFileName(
            self, f"Importar {kind}", str(Path.home()), filters
        )
        if not filename:
            return
        try:
            document = self.vault.import_file(Path(filename), kind=kind)
        except Exception as exc:
            QMessageBox.critical(self, "Falha na importação", str(exc))
            return
        self._refresh_documents()
        QMessageBox.information(
            self,
            "Importação concluída",
            f"{document.name} foi adicionado à memória criptografada.",
        )

    def _remove_document(self) -> None:
        item = self.document_list.currentItem()
        if item is None:
            return
        document_id = str(item.data(Qt.ItemDataRole.UserRole))
        if QMessageBox.question(
            self,
            "Remover documento",
            "Remover este documento da memória do James?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.vault.remove_document(document_id)
        self._refresh_documents()

    def _refresh_documents(self) -> None:
        self.document_list.clear()
        for document in self.vault.documents:
            item = QListWidgetItem(f"{document.kind} — {document.name}")
            item.setData(Qt.ItemDataRole.UserRole, document.id)
            item.setToolTip(f"Importado em {document.imported_at}")
            self.document_list.addItem(item)

    def _index_project(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Selecione a pasta raiz do projeto",
            self._default_projects_path(),
        )
        if not folder:
            return
        self._run_project_index(lambda: [self.vault.index_project(Path(folder))])

    def _index_projects_root(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            "Selecione a pasta que contém seus projetos",
            self._default_projects_path(),
        )
        if not folder:
            return
        self._run_project_index(lambda: self.vault.index_projects_root(Path(folder)))

    def _refresh_selected_project(self) -> None:
        item = self.project_list.currentItem()
        if item is None:
            return
        project_id = str(item.data(Qt.ItemDataRole.UserRole))
        self._run_project_index(lambda: [self.vault.refresh_project(project_id)])

    def _run_project_index(self, operation) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            projects = operation()
        except Exception as exc:
            QMessageBox.critical(self, "Falha ao indexar projeto", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._refresh_projects()
        count = len(projects)
        files = sum(project.files_indexed for project in projects)
        QMessageBox.information(
            self,
            "Código indexado",
            f"{count} projeto(s) e {files} arquivo(s) foram analisados diretamente.",
        )

    def _remove_project(self) -> None:
        item = self.project_list.currentItem()
        if item is None:
            return
        project_id = str(item.data(Qt.ItemDataRole.UserRole))
        if QMessageBox.question(
            self,
            "Remover projeto",
            "Remover o índice deste projeto? Os arquivos originais não serão alterados.",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.vault.remove_project(project_id)
        self._refresh_projects()

    def _refresh_projects(self) -> None:
        self.project_list.clear()
        for project in self.vault.projects:
            item = QListWidgetItem(
                f"{project.name} — {project.files_indexed} arquivos analisados"
            )
            item.setData(Qt.ItemDataRole.UserRole, project.id)
            item.setToolTip(
                f"Pasta: {project.root_path}\nAtualizado em: {project.indexed_at}\n\n"
                f"{project.overview[:1_500]}"
            )
            self.project_list.addItem(item)

    def _default_projects_path(self) -> str:
        standard = self.vault.data_dir.parent.parent
        return str(standard if standard.exists() else Path.home())

    def _enroll_person(self, role: str) -> None:
        if self.face_service is None or not self.face_service.available:
            QMessageBox.critical(
                self,
                "Reconhecimento indisponível",
                "Os modelos faciais locais não estão disponíveis. Execute setup.ps1.",
            )
            return
        default_name = self.vault.profile.full_name if role == "owner" else ""
        name, accepted = QInputDialog.getText(
            self,
            "Cadastrar rosto",
            "Nome da pessoa:",
            text=default_name,
        )
        if not accepted or not name.strip():
            return
        QMessageBox.information(
            self,
            "Preparar captura",
            "Olhe para a webcam por alguns segundos e mova levemente o rosto. "
            "As imagens não serão armazenadas.",
        )
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            identity = self.face_service.enroll(name.strip(), role=role)
            if role == "owner" and not self.vault.profile.full_name:
                self.vault.update_profile(full_name=name.strip())
        except Exception as exc:
            QMessageBox.critical(self, "Falha no cadastro facial", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._refresh_people()
        self.add_owner_button.setEnabled(self.vault.owner_identity is None)
        QMessageBox.information(
            self,
            "Pessoa cadastrada",
            f"{identity.name} foi cadastrado(a) localmente como {role}.",
        )

    def _reenroll_person(self) -> None:
        item = self.people_list.currentItem()
        if item is None or self.face_service is None:
            return
        identity_id = str(item.data(Qt.ItemDataRole.UserRole))
        QMessageBox.information(
            self,
            "Preparar recaptura",
            "Olhe para a webcam por alguns segundos. Os frames serão descartados.",
        )
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.face_service.reenroll(identity_id)
        except Exception as exc:
            QMessageBox.critical(self, "Falha na recaptura", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._refresh_people()

    def _remove_person(self) -> None:
        item = self.people_list.currentItem()
        if item is None:
            return
        identity_id = str(item.data(Qt.ItemDataRole.UserRole))
        if QMessageBox.question(
            self,
            "Remover identidade",
            "Remover esta pessoa e seus vetores faciais?",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.vault.remove_identity(identity_id)
        self._refresh_people()
        self.add_owner_button.setEnabled(self.vault.owner_identity is None)

    def _refresh_people(self) -> None:
        self.people_list.clear()
        role_labels = {"owner": "proprietário", "guest": "convidado"}
        for identity in self.vault.identities:
            item = QListWidgetItem(
                f"{identity.name} — {role_labels.get(identity.role, identity.role)} "
                f"— {len(identity.face_embeddings)} amostras"
            )
            item.setData(Qt.ItemDataRole.UserRole, identity.id)
            item.setToolTip(f"Última identificação: {identity.last_seen_at or 'nunca'}")
            self.people_list.addItem(item)

    def _refresh_security(self) -> None:
        self.security_list.clear()
        for event in self.vault.security_audit:
            item = QListWidgetItem(
                f"{event.created_at} — {event.actor_name} — {event.outcome}\n{event.detail}"
            )
            item.setToolTip(f"Ação: {event.action}")
            self.security_list.addItem(item)
