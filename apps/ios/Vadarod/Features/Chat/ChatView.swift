import SwiftUI

struct ChatView: View {
    let model: ChatViewModel
    let openMenu: () -> Void
    let newChat: () -> Void
    let openSettings: () -> Void
    let openDraft: (String) -> Void
    @Binding var showsStart: Bool
    @FocusState private var composing: Bool
    @State private var dictation = ChatDictation()
    @Environment(\.scenePhase) private var scenePhase
    @State private var isFollowingLatest = true
    @State private var messageTrace: MessageTrace?

    private struct MessageTrace: Identifiable { let id: String }
    @Environment(\.theme) var theme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(spacing: 0) {
            chatHeader
            if let notice = dictation.notice {
                Text(notice).font(.footnote).foregroundStyle(theme.textSecondary)
                    .padding(.horizontal, 20).padding(.bottom, 6)
            }
            if let activity {
                HStack(spacing: 8) {
                    StartOrbView(diameter: 20, animated: activity.animated)
                    Label(activity.title, systemImage: activity.icon)
                }
                .font(.subheadline.bold()).foregroundStyle(theme.accent)
                .accessibilityIdentifier(activity.icon == "waveform" ? "voiceListening" : "mascotActivity")
            }
            FeedbackView(model: model, openSettings: showSettings)
            if showsStart {
                startScreen
            } else {
                ScrollViewReader { reader in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 14) {
                        if model.conversation?.messages.isEmpty != false {
                            WelcomeMini(select: { prompt in
                                model.replaceComposerText(prompt)
                                sendComposer()
                            })
                                .disabled(model.working || model.offline || model.awaitingPayment
                                          || (!model.ready && model.state != .idle))
                                .padding(.top, 16)
                        }
                        ForEach(model.conversation?.messages ?? []) { message in
                            MessageBubble(
                                message: message,
                                retry: retryAction(for: message),
                                retryEnabled: retryAvailability(for: message),
                                choose: choiceAction(for: message),
                                choicesEnabled: !model.working,
                                explainForecast: explanation(for: message),
                                clarifyLegal: startComposing
                            )
                        }
                        if let draft = model.conversation?.activeDraft {
                            Button { composing = false; dictation.stop(); openDraft(draft.draftId) } label: {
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
                .scrollIndicators(.hidden)
                .defaultScrollAnchor(model.conversation?.messages.isEmpty == false ? .bottom : .top, for: .initialOffset)
                .defaultScrollAnchor(
                    isFollowingLatest && model.conversation?.messages.isEmpty == false ? .bottom : nil,
                    for: .sizeChanges
                )
                .scrollDismissesKeyboard(.interactively)
                .onChange(of: model.settings.conversationID) { isFollowingLatest = true }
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
        }
        .onDisappear { dictation.stop() }
        .onChange(of: composing) { _, focused in
            if focused {
                dictation.stop()
                showsStart = false
            }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .background { dictation.stop() }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            ChatComposer(
                model: model, composing: $composing, send: sendComposer, newChat: startNewChat,
                requestingPermission: dictation.requestingPermission, listening: dictation.isListening, finishing: dictation.isFinishing, toggleVoice: toggleVoice
            )
        }
        .background { HomeBackground() }
        .toolbarVisibility(.hidden, for: .navigationBar)
        .sheet(item: $messageTrace) { trace in
            TraceSheet(traceID: trace.id, api: APIClient(settings: model.settings))
        }
    }

    private var activity: (title: String, icon: String, animated: Bool)? {
        if dictation.requestingPermission { return ("Запрашиваем доступ к микрофону…", "mic", false) }
        if dictation.isListening { return ("Слушаю…", "waveform", true) }
        if dictation.isFinishing { return ("Обрабатываю запись…", "waveform", true) }
        if model.sendingMessage { return ("Думаю…", "ellipsis.bubble", true) }
        if model.awaitingPayment { return ("Сверяю статус", "hourglass", true) }
        if case .failed = model.state { return ("Не удалось подключиться", "exclamationmark.circle", false) }
        if let message = model.conversation?.messages.last,
           case let .status(status) = message.payload {
            switch status.status {
            case "processing": return ("Обработка платежа", "hourglass", true)
            case "accepted":
                return (model.simulation ? "Поручение принято в симуляторе" : "Поручение принято", "checkmark.circle", false)
            case "executed":
                return (model.simulation ? "Поручение исполнено в симуляторе" : "Поручение исполнено", "checkmark.circle", false)
            case "rejected": return ("Платёж не выполнен", "exclamationmark.circle", false)
            case "cancelled": return ("Черновик отменён", "xmark.circle", false)
            default: break
            }
        }
        return nil
    }

    private func toggleVoice() {
        if dictation.requestingPermission {
            dictation.stop()
        } else if dictation.isListening {
            dictation.finish()
        } else {
            composing = false
            let prefix = model.input.trimmingCharacters(in: .whitespacesAndNewlines)
            dictation.start { [weak model] words in
                model?.replaceComposerText([prefix, words].filter { !$0.isEmpty }.joined(separator: " "), inputMode: .voice)
            }
        }
    }

    private func sendComposer() {
        dictation.stop()
        if model.state == .idle { showSettings() }
        else {
            showsStart = false
            composing = false
            model.send()
        }
    }

    // MARK: - Start screen (shown at launch before entering the chat)
    private var startScreen: some View {
        ScrollView {
            WelcomeMini(select: { prompt in
                model.replaceComposerText(prompt)
                showsStart = false
            })
            .disabled(model.working || model.offline || model.awaitingPayment
                      || (!model.ready && model.state != .idle))
            .padding(.top, 16)
            .padding(.horizontal, 20)
        }
        .scrollIndicators(.hidden)
    }

    private func explanation(for message: Message) -> (() -> Void)? {
        guard message.allowedActions.contains("explain"), let traceID = message.traceId else { return nil }
        return {
            composing = false
            dictation.stop()
            messageTrace = MessageTrace(id: traceID)
        }
    }

    private func choiceAction(for message: Message) -> ((String) -> Void)? {
        guard message.id == model.conversation?.messages.last?.id else { return nil }
        return { reply in
            guard !model.working, message.id == model.conversation?.messages.last?.id else { return }
            model.replaceComposerText(reply)
            startComposing()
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
            Button { composing = false; dictation.stop(); openMenu() } label: {
                EmeraldIcon(symbol: "line.3.horizontal")
                    .emeraldSurface(Circle(), material: .ultraThinMaterial)
            }
            .accessibilityLabel("Меню").accessibilityIdentifier("chatHistory")

            Spacer()
            VStack(spacing: 2) {
                Text("BUBI").font(.title2.weight(.bold)).foregroundStyle(theme.text)
                HStack(spacing: 4) {
                    Text(model.simulation ? "Симуляция" : "Vadarod").font(.system(size: 12, weight: .medium))
                    Circle().fill(theme.accent).frame(width: 5, height: 5)
                }.foregroundStyle(theme.accent)
            }
            Spacer()

            Button(action: startNewChat) {
                EmeraldIcon(symbol: "plus")
                    .emeraldSurface(Circle(), material: .ultraThinMaterial)
            }
            .accessibilityLabel("Новый диалог").accessibilityIdentifier("newChat")
            .disabled(model.working || model.offline)
        }
        .buttonStyle(PressFeedbackStyle())
        .padding(.horizontal, 20).padding(.vertical, 8)
    }

    private func showSettings() {
        composing = false
        dictation.stop()
        openSettings()
    }

    private func startComposing() {
        dictation.stop()
        composing = true
    }

    private func startNewChat() {
        composing = false
        dictation.stop()
        if !model.settings.token.isEmpty, model.settings.url != nil { showsStart = false }
        newChat()
    }
}

// MARK: - Composer
private struct ChatComposer: View {
    @Bindable var model: ChatViewModel
    var composing: FocusState<Bool>.Binding
    let send: () -> Void
    let newChat: () -> Void
    let requestingPermission: Bool
    let listening: Bool
    let finishing: Bool
    let toggleVoice: () -> Void
    @Environment(\.theme) private var theme

    var body: some View {
        HStack(alignment: .bottom, spacing: 6) {
            TextField("Что нужно сделать?", text: $model.input,
                      prompt: Text("Что нужно сделать?").foregroundStyle(theme.textSecondary), axis: .vertical)
                .font(.body)
                .focused(composing).lineLimit(1...4)
                .accessibilityIdentifier("composer")
                .foregroundStyle(theme.text).tint(theme.accent)
                .padding(.vertical, 11)
                .frame(minHeight: 46, alignment: .leading)
                .layoutPriority(1)
                .disabled(requestingPermission || listening || finishing)

            Button(action: newChat) {
                EmeraldIcon(symbol: "plus")
            }
            .accessibilityLabel("Новый диалог")
            .accessibilityIdentifier("composerNewChat")
            .disabled(model.working || model.offline || requestingPermission || listening || finishing)

            Button(action: toggleVoice) {
                EmeraldIcon(symbol: requestingPermission || listening ? "stop.fill" : "mic")
            }
            .accessibilityLabel(requestingPermission ? "Отменить голосовой ввод" : listening ? "Остановить запись" : "Голосовой ввод")
            .accessibilityIdentifier("voiceInput")
            .disabled(finishing)

            Button(action: send) {
                EmeraldIcon(symbol: "arrow.up", emphasized: true)
            }
            .accessibilityLabel("Отправить")
            .disabled(requestingPermission || listening || finishing || model.input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                      || (!model.ready && model.state != .idle) || model.working || model.awaitingPayment)
        }
        .buttonStyle(PressFeedbackStyle())
        .padding(.leading, 17).padding(.trailing, 7).padding(.vertical, 7)
        .emeraldSurface(RoundedRectangle(cornerRadius: 32), material: .thinMaterial)
        .frame(maxWidth: 660)
        .padding(.horizontal, 16).padding(.vertical, 8)
    }
}

// MARK: - Welcome Mini (for inside chat when empty)
struct WelcomeMini: View {
    let select: (String) -> Void
    @Environment(\.theme) var theme
    private let prompts = [
        ("list.bullet.rectangle", "Оплатить счёт", "Хочу оплатить счёт"),
        ("building.columns", "Уплатить налоги", "Хочу уплатить налоги"),
        ("person.2", "Выплатить зарплату", "Хочу выплатить зарплату"),
        ("arrow.left.arrow.right", "Перевести себе", "Хочу перевести себе деньги")
    ]

    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            hero
            Text("Быстрые действия")
                .font(.headline)
                .foregroundStyle(theme.text)
                .accessibilityAddTraits(.isHeader)
            LazyVGrid(columns: typeSize.isAccessibilitySize
                      ? [GridItem(.flexible())]
                      : [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)], spacing: 12) {
                ForEach(prompts, id: \.1) { icon, title, prompt in
                    Button { select(prompt) } label: { actionCard(icon: icon, title: title) }
                        .buttonStyle(PressFeedbackStyle())
                }
            }
        }
        .frame(maxWidth: 660)
        .frame(maxWidth: .infinity)
    }

    private var hero: some View {
        VStack(spacing: 12) {
            StartOrbView(diameter: 150, showsOrbit: true)
                .frame(height: 190)
                .accessibilityHidden(true)
            VStack(spacing: 2) {
                Text("Чем помочь")
                    .foregroundStyle(theme.text)
                Text("вашему бизнесу?")
                    .foregroundStyle(theme.accent)
            }
            .font(.system(size: 28, weight: .bold, design: .rounded))
            .lineLimit(1)
            .minimumScaleFactor(0.75)
            .accessibilityElement(children: .combine)
            .accessibilityLabel("Чем помочь вашему бизнесу?")
            .accessibilityAddTraits(.isHeader)
            Text("Платежи, документы и финансы в одном чате с AI")
                .font(.subheadline)
                .foregroundStyle(theme.textSecondary)
        }
        .multilineTextAlignment(.center)
        .frame(maxWidth: .infinity)
        .padding(.vertical, 8)
    }

    private func actionCard(icon: String, title: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Image(systemName: icon)
                    .font(.system(size: 17, weight: .medium))
                    .foregroundStyle(theme.accent)
                    .frame(width: 38, height: 38)
                    .background(theme.accentSoft.opacity(0.76), in: Circle())
                Spacer()
                Image(systemName: "arrow.up.right")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(theme.textSecondary)
            }
            .accessibilityHidden(true)
            Spacer(minLength: 2)
            Text(title)
                .font(.subheadline.weight(.semibold))
                .foregroundStyle(theme.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity, minHeight: 84, alignment: .topLeading)
        .padding(14)
        .emeraldSurface(RoundedRectangle(cornerRadius: 22))
        .contentShape(RoundedRectangle(cornerRadius: 22))
    }
}
