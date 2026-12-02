import SwiftUI

struct MessageBubble: View {
    @State private var showsTrace = false
    let message: Message
    let model: ChatViewModel
    let openDraft: (String) -> Void
    @Environment(\.theme) var theme
    private var isUser: Bool { message.role == "user" }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            // Header
            Label(isUser ? "Вы" : "BUBI",
                  systemImage: isUser ? "person.circle.fill" : "sparkles.radar")
                .font(.caption.bold())
                .foregroundStyle(theme.accent)

            Text(message.text).foregroundStyle(theme.text)

            // MARK: - B3/B4 Payloads
            switch message.payload {
            case let .search(items):
                if items.isEmpty {
                    Text("Операций не найдено").font(.caption).foregroundStyle(theme.textSecondary)
                }
                ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                    Divider().overlay(theme.divider)
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(item.amount + " " + item.currency).font(.headline).foregroundStyle(theme.accent)
                            Text(item.purpose).font(.subheadline).foregroundStyle(theme.text)
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(item.date).font(.caption).foregroundStyle(theme.textSecondary)
                            Text(item.status).font(.caption.bold()).foregroundStyle(theme.accent)
                        }
                    }
                }

            case let .draft(draft):
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Label("Черновик", systemImage: "doc.text").font(.headline).foregroundStyle(theme.accent)
                        Spacer()
                        Text("v" + String(draft.version)).font(.caption).foregroundStyle(theme.textSecondary)
                    }
                    Text(draft.amount + " " + draft.currency).font(.title2.bold()).foregroundStyle(theme.text)
                    field("Получатель", draft.recipientName)
                    field("Назначение", draft.purpose)
                }

            case let .forecast(f):
                forecast(f)
            case let .legal(answer):
                ForEach(Array(answer.citations.enumerated()), id: \.offset) { _, source in
                    DisclosureGroup(source.title) {
                        Text(source.locator + " · " + source.asOf).font(.caption)
                        Text(source.excerpt)
                        if let url = URL(string: source.url), url.scheme == "https" {
                            Link("Открыть источник", destination: url)
                        }
                    }
                }
                if let projection = answer.forecast { forecast(projection) }
            case let .status(status):
                if let id = status.documentId { Text("Поручение № " + String(id)).font(.caption) }
                if model.canRetry(status) {
                    Button("Повторить решение", action: model.retry).disabled(model.working || model.offline)
                }

            case let .clarification(missing):
                Label("Уточнение: " + missing.joined(separator: ", "), systemImage: "questionmark.circle")
                    .font(.subheadline).foregroundStyle(theme.accent)

            case let .error(problem):
                Label("Ошибка: " + problem.code, systemImage: "exclamationmark.triangle")
                    .font(.subheadline).foregroundStyle(theme.error)

            default: EmptyView()
            }

            // Draft confirm inline
            if case let .draft(draft) = message.payload, model.conversation?.activeDraft == draft,
               message.allowedActions.contains("confirm") {
                Button("Проверить реквизиты") { openDraft(draft.draftId) }
                    .buttonStyle(PrimaryButton())
                    .padding(.top, 4)
            }

            // Trace
            if !isUser, let trace = message.traceId, !trace.isEmpty, message.allowedActions.contains("explain") {
                Button("Почему?") { showsTrace = true }
                    .font(.caption.monospaced()).foregroundStyle(theme.textTertiary)
            }
        }
        .sheet(isPresented: $showsTrace) {
            TraceSheet(message: message) {
                guard let trace = message.traceId else { throw APIError.decoding }
                return try await model.explanation(trace: trace)
            }
        }
        .padding(16)
        .background(isUser ? theme.accentSoft : theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(theme.divider, lineWidth: isUser ? 0 : 1))
        .padding(isUser ? .leading : .trailing, 22)
        .frame(maxWidth: .infinity, alignment: isUser ? .trailing : .leading)
        .textSelection(.enabled)
    }

    private func forecast(_ value: Forecast) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Label("Прогноз", systemImage: "chart.line.uptrend.xyaxis").font(.headline).foregroundStyle(theme.accent)
            Text("Остаток до (value.until): (value.remaining) (value.currency)").font(.subheadline)
            ForEach(Array(value.items.prefix(3).enumerated()), id: \.offset) { _, item in
                HStack {
                    Text(item.date).font(.caption).foregroundStyle(theme.textSecondary)
                    Spacer()
                    Text(item.amount).font(.subheadline).foregroundStyle(theme.text)
                }
            }
        }
    }

    private func field(_ title: String, _ value: String) -> some View {
        HStack {
            Text(title).font(.caption).foregroundStyle(theme.textSecondary)
            Spacer()
            Text(value).font(.subheadline).foregroundStyle(theme.text)
        }
    }
}
