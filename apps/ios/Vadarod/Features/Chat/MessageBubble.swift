import SwiftUI

struct MessageBubble: View {
    let message: Message
    var workspaceCard = false
    var retry: (() -> Void)?
    var choose: ((String) -> Void)?
    var choicesEnabled = true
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
                            if workspaceCard {
                                Text("Документ № \(item.documentId)").font(.caption).foregroundStyle(theme.textSecondary)
                            }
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
                    if workspaceCard {
                        field("Счёт списания", draft.payerAccount)
                        field("Счёт получателя", draft.recipientAccount)
                        field("Комиссия", draft.commission.map { $0 + " " + draft.currency } ?? "Неизвестна")
                    }
                }

            case let .forecast(forecast):
                forecastDetails(forecast)

            case let .legal(answer):
                Text("Актуально на " + answer.asOf).font(.caption).foregroundStyle(theme.textSecondary)
                ForEach(Array(answer.claims.enumerated()), id: \.offset) { _, claim in
                    VStack(alignment: .leading, spacing: 5) {
                        Text(claim.text).foregroundStyle(theme.text)
                        ForEach(answer.citations.filter { claim.sourceIds.contains($0.id) }, id: \.id) { source in
                            if let url = URL(string: source.url), ["https", "http"].contains(url.scheme) {
                                Link(source.title + " · " + source.locator, destination: url)
                                    .font(.footnote).foregroundStyle(theme.accent)
                            }
                            if !source.excerpt.isEmpty {
                                Text(source.excerpt).font(.caption).foregroundStyle(theme.textSecondary)
                            }
                        }
                    }
                }
                if let forecast = answer.forecast { forecastDetails(forecast) }

            case let .status(status):
                if let documentId = status.documentId {
                    Text("Документ № \(documentId)").font(.subheadline).foregroundStyle(theme.textSecondary)
                }

            case let .explanation(explanation):
                if !explanation.sources.isEmpty { field("Источники", explanation.sources.joined(separator: "\n")) }
                if !explanation.assumptions.isEmpty { field("Допущения", explanation.assumptions.joined(separator: "\n")) }

            case let .clarification(clarification):
                ForEach(Array(clarification.choices.enumerated()), id: \.offset) { _, choice in
                    if let choose {
                        Button { choose(choice.reply) } label: {
                            choiceRow(choice, interactive: true)
                        }
                        .buttonStyle(PressFeedbackStyle())
                        .disabled(!choicesEnabled)
                        .accessibilityHint("Подставляет вариант в поле сообщения")
                    } else {
                        choiceRow(choice, interactive: false)
                    }
                }

            case let .error(problem):
                Label("Ошибка: " + problem.code, systemImage: "exclamationmark.triangle")
                    .font(.subheadline).foregroundStyle(theme.error)

            default: EmptyView()
            }

            if let retry {
                Button("Повторить запрос", action: retry)
                    .buttonStyle(SecondaryButton())
            }
        }
        .padding(16)
        .background(isUser ? theme.accentSoft : theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(theme.divider, lineWidth: isUser ? 0 : 1))
        .padding(isUser ? .leading : .trailing, workspaceCard ? 0 : 22)
        .frame(maxWidth: .infinity, alignment: isUser ? .trailing : .leading)
        .textSelection(.enabled)
    }

    private func choiceRow(_ choice: Payload.Clarification.Choice, interactive: Bool) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: choice.icon)
                .foregroundStyle(theme.accent)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(choice.title)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(theme.text)
                if let detail = choice.detail {
                    Text(detail).font(.caption).foregroundStyle(theme.textSecondary)
                }
            }
            .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            if interactive {
                Image(systemName: "arrow.turn.down.left")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(theme.accent)
                    .accessibilityHidden(true)
            }
        }
        .padding(12)
        .frame(minHeight: 44, alignment: .leading)
        .background(theme.surfaceSecondary, in: RoundedRectangle(cornerRadius: 12))
        .contentShape(RoundedRectangle(cornerRadius: 12))
        .accessibilityElement(children: .combine)
    }

    private func forecastDetails(_ forecast: Forecast) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Label("Прогноз до " + forecast.until, systemImage: "chart.line.uptrend.xyaxis")
                .font(.headline).foregroundStyle(theme.accent)
            field("Текущий баланс", forecast.balance + " " + forecast.currency)
            field("Ожидаемый остаток", forecast.remaining + " " + forecast.currency)
            if let deficit = forecast.firstDeficit {
                field("Первый дефицит · " + deficit.date, deficit.amount + " " + forecast.currency)
            }
            ForEach(Array(forecast.items.enumerated()), id: \.offset) { _, item in
                let label = (item.estimated == true ? "Оценка · " : "") + (item.label ?? "Расход")
                field(item.date + " · " + label, item.amount + " " + forecast.currency)
            }
            field("Комиссия", forecast.commission.map { $0 + " " + forecast.currency } ?? "Неизвестна")
            if let expenses = forecast.unknownExpenses, !expenses.isEmpty {
                field("Неучтённые расходы", expenses.joined(separator: "\n"))
            }
            if let income = forecast.incomeScenario {
                field("Остаток с поступлениями", income.remaining + " " + forecast.currency)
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
