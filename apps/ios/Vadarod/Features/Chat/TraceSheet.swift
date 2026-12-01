import SwiftUI

struct TraceSheet: View {
    let message: Message
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                field("messageId", message.messageId)
                if let trace = message.traceId { field("traceId", trace) }
                field("kind", message.kind)
                field("text", message.text)
                field("data", message.data.formatted)
                field("actions", message.actions.joined(separator: ", "))
                if case .explanation = message.payload {
                    EmptyView()
                } else {
                    Text("Трассировка уровня B3-B4").font(.footnote).foregroundStyle(.secondary)
                }
            }
            .scrollContentBackground(.hidden)
            .background(Theme.glassGradient)
            .navigationTitle("Трассировка").navigationBarTitleDisplayMode(.inline)
            .toolbar { Button("Готово") { dismiss() } }
        }
    }

    private func field(_ name: String, _ value: String) -> some View {
        Section(name) {
            Text(value).font(.callout.monospaced())
                .foregroundStyle(Theme.text)
                .textSelection(.enabled)
                .listRowBackground(Color.white.opacity(0.08))
        }
    }
}