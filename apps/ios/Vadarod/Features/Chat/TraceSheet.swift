import SwiftUI

struct TraceSheet: View {
    let message: Message
    @Environment(\.dismiss) private var dismiss
    @Environment(\.theme) var theme

    var body: some View {
        NavigationStack {
            List {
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