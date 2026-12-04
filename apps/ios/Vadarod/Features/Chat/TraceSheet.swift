import SwiftUI

struct TraceSheet: View {
    let traceID: String
    let message: Message
    let api: APIClient
    @Environment(\.dismiss) private var dismiss
    @Environment(\.theme) private var theme
    @State private var response: Message?
    @State private var error: String?
    @State private var attempt = 0

    private var legalAnswer: LegalAnswer? {
        guard case let .legal(answer) = message.payload else { return nil }
        return answer
    }

    var body: some View {
        NavigationStack {
            List {
                if let legalAnswer {
                    let claims = legalAnswer.claims.map(\.text)
                    section("Что произошло", claims.isEmpty ? [message.text] : claims)
                    if let forecast = legalAnswer.forecast {
                        section("Прогноз остатка", [
                            "Текущий остаток: \(forecast.balance) \(forecast.currency).",
                            "Ожидаемый остаток: \(forecast.remaining) \(forecast.currency)."
                        ])
                        section("Допущения", (forecast.assumptions ?? []) + (forecast.unknownExpenses ?? []))
                    }
                    legalSources(legalAnswer.citations)
                } else if let response {
                    if case let .explanation(details) = response.payload {
                        section("Что произошло", details.steps.isEmpty ? [response.text] : details.steps)
                        section("Источники", details.sources)
                        section("Допущения", details.assumptions)
                    } else {
                        section("Ответ сервера", [response.text])
                    }
                } else if let error {
                    Text(error).foregroundStyle(theme.error)
                    Button("Повторить") {
                        self.error = nil
                        attempt += 1
                    }.tint(theme.accent)
                } else {
                    ProgressView("Получаем объяснение…")
                }
                Section {
                    DisclosureGroup("Для поддержки") {
                        Text("Идентификатор запроса")
                            .font(.caption).foregroundStyle(theme.textSecondary)
                        Text(traceID).font(.footnote).textSelection(.enabled)
                    }
                    .tint(theme.accent)
                    .listRowBackground(theme.surface)
                }
            }
            .scrollContentBackground(.hidden)
            .background(theme.bg)
            .navigationTitle("Почему?").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Готово") { dismiss() }.foregroundStyle(theme.accent) }
            .task(id: attempt) {
                guard legalAnswer == nil else { return }
                do {
                    let result = try await api.request(["traces", traceID, "explanation"])
                    response = try result.decode(Message.self)
                } catch {
                    if !Task.isCancelled {
                        self.error = (error as? APIError)?.notice ?? APIError.network.notice
                    }
                }
            }
        }
    }

    @ViewBuilder private func legalSources(_ sources: [LegalAnswer.Citation]) -> some View {
        if !sources.isEmpty {
            Section("Источники") {
                ForEach(sources, id: \.id) { source in
                    if let url = URL(string: source.url),
                       ["https", "http"].contains(url.scheme ?? ""), url.host != nil {
                        Link(destination: url) {
                            sourceLabel(source, showsLink: true)
                        }
                        .listRowBackground(theme.surface)
                    } else {
                        sourceLabel(source, showsLink: false).listRowBackground(theme.surface)
                    }
                }
            }
        }
    }

    private func sourceLabel(_ source: LegalAnswer.Citation, showsLink: Bool) -> some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 4) {
                Text(source.title).foregroundStyle(theme.text)
                if !source.locator.isEmpty {
                    Text(source.locator).font(.footnote).foregroundStyle(theme.textSecondary)
                }
            }
            Spacer(minLength: 8)
            if showsLink {
                Image(systemName: "arrow.up.right").font(.footnote).foregroundStyle(theme.accent)
                    .accessibilityHidden(true)
            }
        }
    }

    @ViewBuilder private func section(_ title: String, _ values: [String]) -> some View {
        if !values.isEmpty {
            Section(title) {
                ForEach(Array(values.enumerated()), id: \.offset) { _, value in
                    Text(value).foregroundStyle(theme.text).textSelection(.enabled)
                        .listRowBackground(theme.surface)
                }
            }
        }
    }
}
