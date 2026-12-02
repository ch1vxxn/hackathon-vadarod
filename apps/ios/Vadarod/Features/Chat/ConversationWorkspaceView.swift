import SwiftUI

struct ConversationWorkspaceView: View {
    let settings: DemoSettings
    let openSettings: () -> Void

    @Environment(\.theme) private var theme
    @State private var query = ""
    @State private var documents: [BankDocument] = []
    @State private var offset = 0
    @State private var canLoadMore = false
    @State private var loading = false
    @State private var hasLoaded = false
    @State private var error: String?
    @State private var retryNumber = 0
    @State private var appendNext = false
    @State private var failedWasAppend = false
    private let pageSize = 100

    private var hasSession: Bool { settings.hasConnection }

    private var matches: [BankDocument] {
        let term = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !term.isEmpty else { return documents }
        return documents.filter { row in
            [String(row.id), row.status.name, row.counterparty, row.purpose, row.date,
             row.amount, row.payer, row.recipient].compactMap { $0 }
                .contains { $0.localizedStandardContains(term) }
        }
    }

    var body: some View {
        let shown = matches
        ScrollView {
            LazyVStack(spacing: 12) {
                if !hasSession {
                    panel(
                        "Документы пока недоступны",
                        detail: "Для просмотра документов нужно подключение.",
                        action: DemoSettings.allowsConnectionEditing ? ("Настройки", openSettings) : nil
                    )
                } else {
                    if !hasLoaded && error == nil { ProgressView("Загрузка документов…") }
                    if let error {
                        panel("Не удалось загрузить документы", detail: error,
                              action: ("Повторить", { reload(appending: failedWasAppend) }))
                    } else if hasLoaded && !loading && shown.isEmpty {
                        panel(query.isEmpty ? "Документов пока нет" : "Совпадений нет",
                              detail: query.isEmpty ? "На сервере нет документов этого клиента." :
                                "Измените запрос или загрузите ещё документы.")
                    }
                    ForEach(shown) { document in DocumentCard(document: document) }
                    if canLoadMore && error == nil {
                        Button(loading ? "Загрузка…" : "Загрузить ещё") { reload(appending: true) }
                            .buttonStyle(SecondaryButton())
                            .disabled(loading)
                    }
                }
            }
            .padding(20)
        }
        .background(theme.bg.ignoresSafeArea())
        .navigationTitle("Документы")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar(.visible, for: .navigationBar)
        .searchable(text: $query, prompt: "Поиск по загруженным документам")
        .task(id: retryNumber) { await load(appending: appendNext) }
        .refreshable { await load(appending: false) }
    }

    private func reload(appending: Bool) {
        appendNext = appending
        retryNumber += 1
    }

    private func load(appending: Bool) async {
        guard hasSession, !loading else { return }
        loading = true
        error = nil
        defer { loading = false }
        do {
            let page = try await APIClient(settings: settings).documents(
                offset: appending ? offset : 0, limit: pageSize
            )
            try Task.checkCancellation()
            var known = Set(appending ? documents.map(\.id) : [])
            let unique = page.filter { known.insert($0.id).inserted }
            documents = appending ? documents + unique : unique
            offset = (appending ? offset : 0) + page.count
            canLoadMore = page.count == pageSize
            hasLoaded = true
        } catch is CancellationError {
            return
        } catch {
            failedWasAppend = appending
            if case APIError.notFound = error {
                self.error = "Документы недоступны для этого сеанса."
            } else {
                self.error = (error as? APIError ?? .network).notice
            }
        }
    }

    private func panel(_ title: String, detail: String,
                       action: (title: String, run: () -> Void)? = nil) -> some View {
        VStack(spacing: 10) {
            Label(title, systemImage: "doc.on.doc").font(.headline)
            Text(detail).font(.subheadline).foregroundStyle(theme.textSecondary)
            if let action {
                Button(action.title, action: action.run).buttonStyle(SecondaryButton())
            }
        }
        .multilineTextAlignment(.center)
        .foregroundStyle(theme.text)
        .padding(18)
        .frame(maxWidth: .infinity)
        .glass()
    }
}

private struct DocumentCard: View {
    let document: BankDocument
    @Environment(\.theme) private var theme

    var body: some View {
        DisclosureGroup {
            VStack(alignment: .leading, spacing: 10) {
                detail("Назначение", document.purpose)
                detail("Счёт списания", document.payer)
                detail("Счёт получателя", document.recipient)
                detail("Статус", document.status.businessDescription)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.top, 8)
            .textSelection(.enabled)
        } label: {
            VStack(alignment: .leading, spacing: 5) {
                Label("Документ № \(document.id)", systemImage: "doc.text")
                    .font(.subheadline.weight(.semibold))
                if let title = document.counterparty {
                    Text(title).font(.subheadline)
                }
                if let amount = document.amount {
                    Text(amount).font(.headline).foregroundStyle(theme.accent)
                }
                Text([document.date, document.status.name].compactMap { $0 }.joined(separator: " · "))
                    .font(.caption).foregroundStyle(theme.textSecondary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(14)
        .foregroundStyle(theme.text)
        .tint(theme.accent)
        .glass(radius: 18)
        .accessibilityIdentifier("bankDocument-\(document.id)")
    }

    @ViewBuilder private func detail(_ title: String, _ value: String?) -> some View {
        if let value {
            VStack(alignment: .leading, spacing: 3) {
                Text(title).font(.caption).foregroundStyle(theme.textSecondary)
                Text(value).font(.subheadline)
            }
        }
    }
}
