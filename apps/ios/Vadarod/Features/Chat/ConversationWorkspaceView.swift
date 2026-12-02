import SwiftUI
import Charts

struct ConversationWorkspaceView: View {
    enum Section {
        case analytics, documents

        var title: String { self == .analytics ? "Аналитика" : "Документы" }
    }

    let model: ChatViewModel
    let section: Section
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
                switch section {
                case .analytics:
                    if let forecast = messages.reversed().lazy.compactMap(\.forecast).first {
                        ForecastChart(forecast: forecast)
                        ForecastDetails(forecast: forecast)
                    } else if canShowEmptyState {
                        emptyPanel(
                            "Финансовый прогноз", icon: "chart.xyaxis.line",
                            detail: "Запросите прогноз, чтобы увидеть баланс и ожидаемый остаток.",
                            action: ("Запросить прогноз", "Хватит ли денег на оплату и аренду?")
                        )
                    }
                case .documents:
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
            }
            .padding(20)
        }
        .background(theme.bg.ignoresSafeArea())
        .navigationTitle(section.title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar(.visible, for: .navigationBar)
        .modifier(DocumentSearch(enabled: section == .documents, query: $query))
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

private struct DocumentSearch: ViewModifier {
    let enabled: Bool
    @Binding var query: String

    func body(content: Content) -> some View {
        if enabled {
            content.searchable(text: $query, prompt: "Поиск по документам диалога")
        } else {
            content
        }
    }
}


private struct ForecastChart: View {
    let forecast: Forecast
    @Environment(\.theme) private var theme

    var body: some View {
        let expenses = forecast.items.sorted { $0.date < $1.date }
        let points = expenses.enumerated().compactMap { index, item in
            Double(item.amount).flatMap { $0.isFinite ? Point(id: index, date: item.date, amount: $0) : nil }
        }
        if !points.isEmpty {
            VStack(alignment: .leading, spacing: 12) {
                Text("Списания · " + forecast.currency).font(.headline)
                Chart(points) { point in
                    LineMark(x: .value("Порядок", point.id), y: .value("Сумма", point.amount))
                    PointMark(x: .value("Порядок", point.id), y: .value("Сумма", point.amount))
                        .accessibilityLabel(point.date)
                        .accessibilityValue(point.amount.formatted() + " " + forecast.currency)
                }
                .chartXAxis {
                    AxisMarks(values: points.count > 4 ? [0, points.count - 1] : points.map(\.id)) { value in
                        AxisValueLabel {
                            if let index = value.as(Int.self), let point = points.first(where: { $0.id == index }) {
                                Text(String(point.date.suffix(5)))
                            }
                        }
                    }
                }
                .foregroundStyle(theme.accent)
                .frame(height: 154)
            }
            .foregroundStyle(theme.text).padding(16).glass()
        }
    }

    private struct Point: Identifiable {
        let id: Int
        let date: String
        let amount: Double
    }
}

private struct ForecastDetails: View {
    let forecast: Forecast
    @Environment(\.theme) private var theme

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Label("Прогноз до " + forecast.until, systemImage: "chart.xyaxis.line")
                .font(.headline)
                .foregroundStyle(theme.accent)
            amount(forecast.remaining)
                .font(.title2.bold())
            Text(forecast.remaining.hasPrefix("-") ? "Дефицит на конец периода" : "Ожидаемый остаток")
                .foregroundStyle(theme.textSecondary)
            if let deficit = forecast.firstDeficit { firstDeficit(deficit) }
            if let account = forecast.account, !account.isEmpty {
                LabeledContent("Счёт", value: account)
            }
            LabeledContent("Баланс на " + forecast.asOf) { amount(forecast.balance) }
            entries(forecast.items, fallback: "Списание")
            if let commission = forecast.commission {
                LabeledContent("Комиссия") { amount(commission) }
            } else {
                Text("Комиссия неизвестна.").foregroundStyle(theme.textSecondary)
            }
            if let unknown = forecast.unknownExpenses, !unknown.isEmpty {
                Text("Неучтённые расходы").font(.headline)
                notes(unknown)
            }
            if let income = forecast.incomeScenario {
                Divider()
                Text("Если поступления придут").font(.headline)
                entries(income.items, fallback: "Поступление")
                LabeledContent("Итоговый остаток") { amount(income.remaining) }
                if let deficit = income.firstDeficit { firstDeficit(deficit) }
            }
            notes(forecast.assumptions ?? [])
        }
        .font(.subheadline)
        .foregroundStyle(theme.text)
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glass()
    }

    private func amount(_ value: String) -> Text {
        Text(value + " " + forecast.currency)
    }

    private func firstDeficit(_ deficit: Forecast.Deficit) -> some View {
        LabeledContent("Первый дефицит " + deficit.date) { amount(deficit.amount) }
    }

    private func entries(_ items: [Forecast.Expense], fallback: String) -> some View {
        ForEach(Array(items.enumerated()), id: \.offset) { _, item in
            LabeledContent {
                amount(item.amount)
            } label: {
                VStack(alignment: .leading, spacing: 4) {
                    Text(item.date + " · " + (item.label ?? fallback))
                    let source = item.source
                    let sourceLabel = source == "user" ? "Данные пользователя"
                        : source.hasPrefix("document:") ? "Документ № " + source.dropFirst(9) : source
                    Text((item.estimated == true ? "Оценка · " : "") + sourceLabel)
                        .font(.caption)
                        .foregroundStyle(theme.textSecondary)
                }
            }
        }
    }

    private func notes(_ values: [String]) -> some View {
        ForEach(Array(values.enumerated()), id: \.offset) { _, value in
            Text(value).foregroundStyle(theme.textSecondary)
        }
    }
}
