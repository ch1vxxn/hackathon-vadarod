import SwiftUI

struct TraceSheet: View {
    let traceID: String
    let api: APIClient
    @Environment(\.dismiss) private var dismiss
    @Environment(\.theme) private var theme
    @State private var response: Message?
    @State private var error: String?
    @State private var attempt = 0

    var body: some View {
        NavigationStack {
            List {
                if let response {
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
                section("Идентификатор запроса", [traceID])
            }
            .scrollContentBackground(.hidden)
            .background(theme.bg)
            .navigationTitle("Почему?").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Готово") { dismiss() }.foregroundStyle(theme.accent) }
            .task(id: attempt) {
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
