import SwiftUI

struct ConversationWorkspaceView: View {
    let model: ChatViewModel
    let openSettings: () -> Void
    let ask: (String) -> Void

    @Environment(\.theme) private var theme
    @State private var query = ""

    private var messages: [Message] { model.conversation?.messages ?? [] }
    private var searchTerm: String { query.trimmingCharacters(in: .whitespacesAndNewlines) }

    private var documents: [Message] {
        messages.filter { message in
            switch message.payload {
            case .search, .draft, .status:
                return searchTerm.isEmpty
                    || message.text.localizedStandardContains(searchTerm)
                    || message.data.formatted.localizedStandardContains(searchTerm)
            default:
                return false
            }
        }
    }

    var body: some View {
        ScrollView {
            VStack(spacing: 16) {
                FeedbackView(model: model, openSettings: openSettings)
                if documents.isEmpty, canShowEmptyState {
                    emptyPanel(
                        searchTerm.isEmpty ? "Документы диалога" : "Совпадений нет",
                        icon: "doc.on.doc",
                        detail: searchTerm.isEmpty
                            ? "Здесь появятся найденные платежи, черновики и их статусы."
                            : "Измените поисковый запрос.",
                        action: searchTerm.isEmpty
                            ? ("Найти платёж", "Найди последнюю оплату Альфе")
                            : nil
                    )
                }
                ForEach(documents) { message in
                    MessageBubble(message: message, workspaceCard: true)
                }
            }
            .padding(20)
        }
        .scrollIndicators(.hidden)
        .background(theme.bg.ignoresSafeArea())
        .navigationTitle("Документы")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar(.visible, for: .navigationBar)
        .searchable(text: $query, prompt: "Поиск по документам диалога")
    }

    private var canShowEmptyState: Bool {
        switch model.state {
        case .idle, .loading, .sending, .processing, .failed: return false
        default: return true
        }
    }

    private func emptyPanel(
        _ title: String,
        icon: String,
        detail: String,
        action: (title: String, prompt: String)?
    ) -> some View {
        VStack(spacing: 12) {
            Label(title, systemImage: icon)
                .font(.headline)
                .foregroundStyle(theme.text)
            Text(detail)
                .font(.subheadline)
                .foregroundStyle(theme.textSecondary)
            if let action {
                Button(action.title) { ask(action.prompt) }
                    .disabled(!model.ready || model.working || model.awaitingPayment)
                    .buttonStyle(PrimaryButton())
            }
        }
        .multilineTextAlignment(.center)
        .padding(20)
        .frame(maxWidth: .infinity)
        .glass()
    }
}
