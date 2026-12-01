import SwiftUI

struct MessageBubble: View {
    @State private var showsTrace = false
    let message: Message
    private var user: Bool { message.role == "user" }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label(message.role == "user" ? "Вы" : "BUBI", systemImage: user ? "person.circle" : "sparkles.radar")
                .font(.caption.bold())
                .foregroundStyle(Theme.green)

            Text(message.text)
                .foregroundStyle(user ? Theme.ink : Theme.text)

            // MARK: - B3/B4 Payload rendering
            switch message.payload {
            case let .search(items):
                if items.isEmpty {
                    Text("Операций не найдено").font(.caption).foregroundStyle(Theme.textMuted)
                }
                ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                    Divider().overlay(Theme.glassBorder)
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(item.amount + " " + item.currency).font(.headline).foregroundStyle(Theme.green)
                            Text(item.purpose).font(.subheadline).foregroundStyle(Theme.text)
                        }
                        Spacer()
                        VStack(alignment: .trailing, spacing: 2) {
                            Text(item.date).font(.caption).foregroundStyle(Theme.textMuted)
                            Text(item.status).font(.caption.bold()).foregroundStyle(Theme.green)
                        }
                    }
                }

            case let .draft(draft):
                VStack(alignment: .leading, spacing: 6) {
                    Label("Черновик платежа", systemImage: "doc.text").font(.headline).foregroundStyle(Theme.green)
                    HStack {
                        Text(draft.amount + " " + draft.currency).font(.title2.bold()).foregroundStyle(Theme.text)
                        Spacer()
                        Text("v" + String(draft.version)).font(.caption).foregroundStyle(Theme.textMuted)
                    }
                    fieldRow("Получатель", draft.recipientName)
                    fieldRow("Назначение", draft.purpose)
                }

            case let .forecast(forecast):
                VStack(alignment: .leading, spacing: 6) {
                    Label("Финансовый прогноз", systemImage: "chart.line.uptrend.xyaxis")
                        .font(.headline).foregroundStyle(Theme.green)
                    HStack {
                        Text("Остаток: " + forecast.balance + " " + forecast.currency).font(.headline)
                        Spacer()
                        Text("до " + forecast.until).font(.caption).foregroundStyle(Theme.textMuted)
                    }
                    ForEach(Array(forecast.items.prefix(5).enumerated()), id: \.offset) { _, item in
                        HStack {
                            Text(item.date).font(.caption).foregroundStyle(Theme.textMuted)
                            Spacer()
                            Text(item.amount).foregroundStyle(Theme.text)
                        }
                    }
                }

            case let .clarification(missing):
                Label("Уточнение: " + missing.joined(separator: ", "), systemImage: "questionmark.circle")
                    .font(.subheadline).foregroundStyle(Theme.green)

            case let .error(problem):
                VStack(spacing: 4) {
                    Label("Ошибка", systemImage: "exclamationmark.triangle").foregroundStyle(.red)
                    Text(problem.code).font(.caption).foregroundStyle(Theme.textMuted)
                }

            default: EmptyView()
            }

            // Draft card inline
            if case let .draft(draft) = message.payload, message.allowedActions.contains("confirm") {
                HStack(spacing: 12) {
                    Button { } label: {
                        Label("Подтвердить", systemImage: "checkmark.circle.fill")
                            .frame(maxWidth: .infinity)
                            .font(.subheadline.weight(.semibold))
                    }
                    .buttonStyle(.plain)
                    .padding(12)
                    .background(Capsule().fill(Theme.green))
                    .foregroundStyle(.white)
                }
                .padding(.top, 4)
            }

            if !user, let trace = message.traceId, !trace.isEmpty {
                Button("trace " + String(trace.prefix(8))) { showsTrace = true }
                    .font(.caption.monospaced())
                    .foregroundStyle(Theme.textMuted)
            }
        }
        .sheet(isPresented: $showsTrace) { TraceSheet(message: message) }
        .padding(16)
        .glass()
        .padding(user ? .leading : .trailing, 22)
        .frame(maxWidth: .infinity, alignment: user ? .trailing : .leading)
        .textSelection(.enabled)
    }

    private func fieldRow(_ label: String, _ value: String) -> some View {
        HStack {
            Text(label).font(.caption).foregroundStyle(Theme.textMuted)
            Spacer()
            Text(value).font(.subheadline).foregroundStyle(Theme.text)
        }
    }
}