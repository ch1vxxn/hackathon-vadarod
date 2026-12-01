import SwiftUI

struct ChatView: View {
    @Bindable var model: ChatViewModel
    let openChat: (() -> Void)?
    let openSettings: () -> Void
    let openDraft: (String) -> Void
    @FocusState private var composing: Bool
    @State private var viewport: CGSize = .zero

    var body: some View {
        VStack(spacing: 0) {
            if openChat != nil { header }
            FeedbackView(model: model, openSettings: openSettings)
            ScrollViewReader { reader in
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        if openChat != nil || model.conversation?.messages.isEmpty != false {
                            WelcomeView(width: viewport.width) { model.input = $0; startComposing() }
                                .padding(.top, 16)
                        }
                        ForEach(openChat == nil ? (model.conversation?.messages ?? []) : []) { message in
                            MessageBubble(message: message)
                        }
                        if openChat == nil, let draft = model.conversation?.activeDraft {
                            Button { composing = false; openDraft(draft.draftId) } label: {
                                Label("Открыть черновик · " + draft.amount + " " + draft.currency, systemImage: "doc.text")
                                    .frame(maxWidth: .infinity).padding(.vertical, 8)
                                    .foregroundStyle(Theme.text)
                            }
                            .buttonStyle(.plain)
                            .glass()
                            .accessibilityIdentifier("openDraft")
                        }
                        Color.clear.frame(height: 1).id("end")
                    }
                    .frame(minHeight: max(0, viewport.height - 16), alignment: openChat == nil ? .top : .center)
                    .padding(.horizontal, 20).padding(.vertical, 8)
                    .background { Color.clear.contentShape(Rectangle()).onTapGesture { composing = false } }
                }
                .onGeometryChange(for: CGSize.self) { $0.size } action: { viewport = $0 }
                .scrollDismissesKeyboard(.interactively)
                .onChange(of: model.conversation?.messages.last?.id) { _, last in
                    if last != nil { reader.scrollTo("end", anchor: .bottom) }
                }
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) { composer }
        .background(Theme.glassGradient.ignoresSafeArea())
        .toolbarVisibility(openChat == nil ? .visible : .hidden, for: .navigationBar)
        .navigationTitle("Диалог BUBI").navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if openChat == nil {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Настройки демо", systemImage: "gearshape", action: openSettings)
                        .foregroundStyle(Theme.green)
                }
            }
        }
        .task { if openChat == nil { composing = true } }
    }

    private var header: some View {
        HStack {
            Button(action: openSettings) {
                Image(systemName: "line.3.horizontal")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(Theme.green)
                    .frame(width: 40, height: 40)
                    .glass()
            }
            .accessibilityLabel("Настройки демо")

            Spacer()
            VStack(spacing: 2) {
                Text("BUBI")
                    .font(.system(size: 22, weight: .bold, design: .rounded))
                    .foregroundStyle(Theme.text)
                HStack(spacing: 4) {
                    Text(model.simulation ? "Симуляция" : "Vadarod")
                        .font(.system(size: 12, weight: .medium))
                    Circle().fill(Theme.green).frame(width: 5, height: 5)
                }
                .foregroundStyle(Theme.green)
            }
            .accessibilityElement(children: .combine)

            Spacer()
            Button(action: startComposing) {
                Image(systemName: "square.and.pencil")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(Theme.green)
                    .frame(width: 40, height: 40)
                    .glass()
            }
            .accessibilityLabel("Открыть диалог")
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 20)
        .padding(.vertical, 8)
    }

    private func startComposing() {
        if let openChat { openChat() } else { composing = true }
    }

    private var composer: some View {
        HStack(spacing: 10) {
            Image(systemName: "paperclip")
                .font(.system(size: 18, weight: .medium))
                .foregroundStyle(Theme.green.opacity(0.8))
            if let openChat {
                Button(action: openChat) {
                    Text(model.input.isEmpty ? "Что нужно сделать?" : model.input)
                        .lineLimit(1)
                        .foregroundStyle(Theme.textMuted)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }.buttonStyle(.plain)
            } else {
                TextField("Что нужно сделать?", text: $model.input, axis: .vertical)
                    .focused($composing).lineLimit(1...4)
                    .foregroundStyle(Theme.text)
                    .tint(Theme.green)
                    .accessibilityIdentifier("composer")
            }
            Button("Отправить", systemImage: "arrow.up") {
                if let openChat { openChat() }
                else if model.state == .setup { openSettings() }
                else { composing = false; model.send() }
            }.labelStyle(.iconOnly).font(.headline).frame(width: 44, height: 44)
                .foregroundStyle(.white)
                .background(Circle().fill(Theme.green))
                .disabled(model.input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || (!model.ready && model.state != .setup))
        }
        .padding(.leading, 16)
        .padding(.trailing, 8)
        .padding(.vertical, 8)
        .glass()
        .padding(.horizontal, 20)
        .padding(.vertical, 8)
    }
}