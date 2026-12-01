import SwiftUI

struct MessageBubble: View {
    @State private var showsTrace = false
    let message: Message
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
                VStack(alignment: .leading, spacing: 6) {
                    Label("Прогноз", systemImage: "chart.line.uptrend.xyaxis").font(.headline).foregroundStyle(theme.accent)
                    Text("Остаток: " + f.balance + " " + f.currency).font(.subheadline)
                    ForEach(Array(f.items.prefix(3).enumerated()), id: \.offset) { _, item in
                        HStack {
                            Text(item.date).font(.caption).foregroundStyle(theme.textSecondary)
                            Spacer()
                            Text(item.amount).font(.subheadline).foregroundStyle(theme.text)
                        }
                    }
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
            if case .draft = message.payload, message.allowedActions.contains("confirm") {
                Button("Подтвердить") { }
                    .buttonStyle(PrimaryButton())
                    .padding(.top, 4)
            }

            // Trace
            if !isUser, let trace = message.traceId, !trace.isEmpty {
                Button("trace " + String(trace.prefix(8))) { showsTrace = true }
                    .font(.caption.monospaced()).foregroundStyle(theme.textTertiary)
            }
        }
        .sheet(isPresented: $showsTrace) { TraceSheet(message: message) }
        .padding(16)
        .background(isUser ? theme.accentSoft : theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(theme.divider, lineWidth: isUser ? 0 : 1))
        .padding(isUser ? .leading : .trailing, 22)
        .frame(maxWidth: .infinity, alignment: isUser ? .trailing : .leading)
        .textSelection(.enabled)
    }

    private func field(_ title: String, _ value: String) -> some View {
        HStack {
            Text(title).font(.caption).foregroundStyle(theme.textSecondary)
            Spacer()
            Text(value).font(.subheadline).foregroundStyle(theme.text)
        }
    }
}