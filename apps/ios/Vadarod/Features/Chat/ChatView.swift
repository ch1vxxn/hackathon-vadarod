import SwiftUI

struct ChatView: View {
    let model: ChatViewModel
    let openChat: (() -> Void)?
    let focusComposerOnEntry: Bool
    let openSettings: () -> Void
    let openDraft: (String) -> Void
    @FocusState private var composing: Bool
    @State private var didRequestInitialFocus = false
    @State private var isFollowingLatest = true
    @State private var forecastTrace: ForecastTrace?

    private struct ForecastTrace: Identifiable { let id: String }
    @Environment(\.theme) var theme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(spacing: 0) {
            if openChat != nil { chatHeader }
            FeedbackView(model: model, openSettings: showSettings)
            ScrollViewReader { reader in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 14) {
                        if openChat != nil || model.conversation?.messages.isEmpty != false {
                            WelcomeMini(select: { model.input = $0; startComposing() })
                                .padding(.top, 16)
                        }
                        ForEach(openChat == nil ? (model.conversation?.messages ?? []) : []) { message in
                            MessageBubble(
                                message: message,
                                retry: retryAction(for: message),
                                retryEnabled: retryAvailability(for: message),
                                choose: choiceAction(for: message),
                                choicesEnabled: !model.working,
                                explainForecast: forecastExplanation(for: message),
                                clarifyLegal: { composing = true }
                            )
                        }
                        if openChat == nil, let draft = model.conversation?.activeDraft {
                            Button { composing = false; openDraft(draft.draftId) } label: {
                                Label("Открыть черновик · " + draft.amount + " " + draft.currency, systemImage: "doc.text")
                                    .frame(maxWidth: .infinity).padding(.vertical, 8)
                                    .foregroundStyle(theme.text)
                            }
                            .buttonStyle(.plain).glass().accessibilityIdentifier("openDraft")
                        }
                        Color.clear.frame(height: 1).id("end")
                    }
                    .padding(.horizontal, 20).padding(.vertical, 8)
                    .background { Color.clear.contentShape(Rectangle()).onTapGesture { composing = false } }
                }
                .defaultScrollAnchor(.bottom, for: .initialOffset)
                .scrollDismissesKeyboard(.interactively)
                .onScrollPhaseChange { previous, phase, context in
                    // Layout changes from the keyboard and new messages do not change
                    // whether the reader wants to follow the end of the conversation.
                    if phase == .interacting {
                        isFollowingLatest = false
                    } else if phase == .idle, previous == .interacting || previous == .decelerating {
                        let geometry = context.geometry
                        isFollowingLatest = geometry.contentSize.height - geometry.visibleRect.maxY <= 120
                    }
                }
                .onChange(of: model.conversation?.messages.last?.id) { previous, last in
                    guard last != nil, previous == nil || isFollowingLatest else { return }
                    let animation: Animation? = reduceMotion || previous == nil ? nil : .easeOut(duration: 0.18)
                    withAnimation(animation) { reader.scrollTo("end", anchor: .bottom) }
                }
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            ChatComposer(model: model, composing: $composing, openChat: openChat, openSettings: showSettings)
        }
        .background(theme.bg.ignoresSafeArea())
        .toolbarVisibility(openChat == nil ? .visible : .hidden, for: .navigationBar)
        .navigationTitle("Диалог BUBI").navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if openChat == nil {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Настройки", systemImage: "gearshape", action: showSettings)
                        .foregroundStyle(theme.accent)
                }
            }
        }
        .sheet(item: $forecastTrace) { trace in
            TraceSheet(traceID: trace.id, api: APIClient(settings: model.settings))
        }
        .task {
            guard focusComposerOnEntry, !didRequestInitialFocus else { return }
            didRequestInitialFocus = true
            composing = true
        }
    }

    private func forecastExplanation(for message: Message) -> (() -> Void)? {
        guard message.allowedActions.contains("explain"), let traceID = message.traceId else { return nil }
        switch message.payload {
        case .forecast:
            break
        case let .legal(answer) where answer.forecast != nil:
            break
        default:
            return nil
        }
        return { composing = false; forecastTrace = ForecastTrace(id: traceID) }
    }

    private func choiceAction(for message: Message) -> ((String) -> Void)? {
        guard message.id == model.conversation?.messages.last?.id else { return nil }
        return { reply in
            guard !model.working, message.id == model.conversation?.messages.last?.id else { return }
            model.input = reply
            composing = true
        }
    }

    private func retryAvailability(for message: Message) -> (() -> Bool)? {
        guard case let .error(problem) = message.payload, problem.code == "BANK_READ_FAILED" else {
            return nil
        }
        return { model.canRetryBankRead }
    }

    private func retryAction(for message: Message) -> (() -> Void)? {
        guard message.allowedActions.contains("retry"), !model.working, !model.offline else { return nil }
        switch message.payload {
        case let .status(status) where status.status == "processing" && status.version != nil:
            return { model.retryPayment(message) }
        case let .error(problem) where problem.code == "BANK_READ_FAILED"
            && message.id == model.conversation?.messages.last?.id && model.ready:
            return { model.retryBankRead() }
        default:
            return nil
        }
    }

    // MARK: - Header
    private var chatHeader: some View {
        HStack {
            Button(action: openSettings) {
                Image(systemName: "line.3.horizontal")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(theme.accent)
                    .frame(width: 40, height: 40)
                    .glass(radius: 12)
            }
            .accessibilityLabel("Настройки")

            Spacer()
            VStack(spacing: 2) {
                Text("BUBI").font(.system(size: 22, weight: .bold, design: .rounded)).foregroundStyle(theme.text)
                HStack(spacing: 4) {
                    Text(model.simulation ? "Симуляция" : "Vadarod").font(.system(size: 12, weight: .medium))
                    Circle().fill(theme.accent).frame(width: 5, height: 5)
                }.foregroundStyle(theme.accent)
            }
            Spacer()

            Button(action: startComposing) {
                Image(systemName: "square.and.pencil")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(theme.accent)
                    .frame(width: 40, height: 40)
                    .glass(radius: 12)
            }
            .accessibilityLabel("Новый диалог")
        }
        .buttonStyle(.plain)
        .padding(.horizontal, 20).padding(.vertical, 8)
    }

    private func showSettings() {
        composing = false
        openSettings()
    }

    private func startComposing() {
        if let openChat { openChat() } else { composing = true }
    }
}

// MARK: - Composer
private struct ChatComposer: View {
    @Bindable var model: ChatViewModel
    var composing: FocusState<Bool>.Binding
    let openChat: (() -> Void)?
    let openSettings: () -> Void
    @Environment(\.theme) private var theme

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "paperclip").font(.system(size: 18, weight: .medium))
                .foregroundStyle(theme.accent.opacity(0.7))
            if let openChat {
                Button(action: openChat) {
                    Text(model.input.isEmpty ? "Что нужно сделать?" : model.input)
                        .lineLimit(1).foregroundStyle(theme.textTertiary)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .contentShape(Rectangle())
                }.buttonStyle(.plain)
                    .accessibilityIdentifier("openComposer")
            } else {
                TextField("Что нужно сделать?", text: $model.input, axis: .vertical)
                    .autocorrectionDisabled()
                    .focused(composing).lineLimit(1...4)
                    .accessibilityIdentifier("composer")
                    .foregroundStyle(theme.text).tint(theme.accent)
            }
            Button("Отправить", systemImage: "arrow.up") {
                if let openChat { openChat() }
                else if model.state == .setup { openSettings() }
                else { model.send() }
            }.labelStyle(.iconOnly).font(.headline).frame(width: 44, height: 44)
                .foregroundStyle(theme.textInverse)
                .background(Circle().fill(theme.accent))
                .buttonStyle(PressFeedbackStyle())
                .disabled(model.input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || (!model.ready && model.state != .setup) || model.working || model.awaitingPayment)
        }
        .padding(.leading, 16).padding(.trailing, 8).padding(.vertical, 8)
        .background(theme.surface, in: RoundedRectangle(cornerRadius: 24))
        .overlay {
            RoundedRectangle(cornerRadius: 24)
                .strokeBorder(theme.glassBorder, lineWidth: 1)
                .allowsHitTesting(false)
        }
        .padding(.horizontal, 20).padding(.vertical, 8)
    }
}

// MARK: - Welcome Mini (for inside chat when empty)
struct WelcomeMini: View {
    let select: (String) -> Void
    @Environment(\.theme) var theme
    private let prompts = [("list.bullet.rectangle", "Оплатить счёт"), ("building.columns", "Уплатить налоги"),
                           ("person.2", "Выплатить зарплату"), ("arrow.left.arrow.right", "Перевести себе")]

    var body: some View {
        VStack(spacing: 14) {
            StartOrbView(diameter: 64, animated: false)
            Text("Чем помочь вашему бизнесу?")
                .font(.system(size: 20, weight: .bold, design: .rounded))
                .foregroundStyle(theme.text)
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                ForEach(prompts, id: \.1) { icon, title in
                    Button { select(title) } label: {
                        HStack {
                            Image(systemName: icon).font(.system(size: 14))
                            Text(title).font(.system(size: 12, weight: .semibold))
                        }
                        .padding(10)
                        .frame(maxWidth: .infinity)
                        .glass(radius: 14)
                        .foregroundStyle(theme.accent)
                    }.buttonStyle(PressFeedbackStyle())
                }
            }
        }
        .padding(20).frame(maxWidth: .infinity)
    }
}