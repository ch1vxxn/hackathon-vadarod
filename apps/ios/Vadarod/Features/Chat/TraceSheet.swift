import SwiftUI

struct TraceSheet: View {
    let message: Message
    let load: @MainActor () async throws -> Message
    @State private var explanation: Message?
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss
    @Environment(\.theme) var theme

    var body: some View {
        NavigationStack {
            List {
                if let explanation {
                    field("Объяснение", explanation.text)
                    if case let .explanation(data) = explanation.payload, !data.assumptions.isEmpty {
                        field("Допущения", data.assumptions.joined(separator: "\n"))
                    }
                } else if let error {
                    field("Объяснение", error)
                } else {
                    ProgressView()
                }
                field("messageId", message.messageId)
                if let trace = message.traceId { field("traceId", trace) }
                field("kind", message.kind)
                field("text", message.text)
                field("data", message.data.formatted)
                field("actions", message.actions.joined(separator: ", "))
            }
            .scrollContentBackground(.hidden)
            .background(theme.bg)
            .navigationTitle("Трассировка").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Готово") { dismiss() }.foregroundStyle(theme.accent) }
            .task {
                do { explanation = try await load() }
                catch { self.error = (error as? APIError)?.notice ?? "Объяснение недоступно." }
            }
        }
    }

    private func field(_ name: String, _ value: String) -> some View {
        Section(name) {
            Text(value).font(.callout.monospaced())
                .foregroundStyle(theme.text).textSelection(.enabled)
                .listRowBackground(theme.surface)
        }
    }
}
