import Foundation
import Observation
import SwiftData
import Network

struct ChatSession: Codable, Identifiable, Equatable {
    let id: String
    var title: String
    var updatedAt: Date
}

@MainActor @Observable
final class ChatViewModel {
    enum State: Equatable { case idle, loading, loaded, sending, processing, success, failed(String) }
    var settings = DemoSettings.load()
    var input = ""
    private var inputMode = APIClient.Outgoing.InputMode.text
    var state = State.idle
    private(set) var conversation: Conversation? {
        didSet {
            if conversation == nil { snapshot = nil }
        }
    }
    @ObservationIgnored private var snapshot: (key: String, bytes: Data)?
    var simulation = false
    var notice: String?
    private(set) var draftChanges: [String] = []
    private var uncertainPayment: APIClient.DraftRef?
    var awaitingPayment: Bool { uncertainPayment != nil }
    private var context: ModelContext?
    private var pendingMessage: APIClient.Outgoing?
    private(set) var outgoingPreview: Message?
    private var localUserIDs: [String: String] = [:]
    private(set) var historyNeedsRefresh = false
    private var busy = false
    private var isConnecting = false
    @ObservationIgnored private var refreshTask: Task<Void, Never>?
    @ObservationIgnored private var historySyncTask: Task<Void, Never>?
    private var retryCreate = false
    private(set) var hasQueuedNewChat = false
    private var pathMonitor: NWPathMonitor?
    private(set) var offline = false
    var sendingMessage: Bool { state == .sending }
    private(set) var sessions: [ChatSession] = []
    private static let sessionsKey = "chatSessions.v1"
    var ready: Bool { !offline && (state == .loaded || state == .success) }
    var hasPendingMessage: Bool { pendingMessage != nil }
    var working: Bool { busy || isConnecting }

    var visibleMessages: [Message] {
        let saved = conversation?.messages ?? []
        guard let outgoingPreview else { return saved }
        return saved + [outgoingPreview]
    }

    func displayID(for message: Message) -> String {
        if message.role == "user", let trace = message.traceId {
            return localUserIDs[trace] ?? message.id
        }
        return message.id
    }

    init() {
        if let data = UserDefaults.standard.data(forKey: Self.sessionsKey) {
            sessions = (try? JSONDecoder().decode([ChatSession].self, from: data)) ?? []
        }
        uncertainPayment = loadUncertainPayment()
    }

    private func saveSessions() {
        if let data = try? JSONEncoder().encode(sessions) {
            UserDefaults.standard.set(data, forKey: Self.sessionsKey)
        }
    }

    private func rememberCurrentChat() {
        let id = conversation?.conversationId ?? settings.conversationID
        guard !id.isEmpty, let messages = conversation?.messages else { return }
        let existing = sessions.firstIndex { $0.id == id }
        let title = messages.first { $0.role == "user" }?.text
            ?? existing.map { sessions[$0].title }
            ?? "Новый диалог"
        let session = ChatSession(id: id, title: title, updatedAt: Date())
        if let existing { sessions[existing] = session }
        else { sessions.append(session) }
        sessions.sort { $0.updatedAt > $1.updatedAt }
        saveSessions()
    }

    func queueNewChat() {
        guard !working else { return }
        hasQueuedNewChat = true
        retryCreate = false
        replaceComposerText("")
        notice = nil
    }

    func openQueuedChat() {
        guard hasQueuedNewChat, !retryCreate else { return }
        newChat()
    }

    private func newChat() {
        guard !working, !offline, settings.hasConnection else { return }
        retryCreate = false
        run {
            var session = self.settings
            do {
                let reply = try await APIClient(settings: session).request(["conversations"], body: Data("{}".utf8))
                session.conversationID = try reply.decode(APIClient.NewConversation.self).conversationId
                let composer = (self.input, self.inputMode)
                self.activate(session)
                self.replaceComposerText(composer.0, inputMode: composer.1)
            } catch {
                self.retryCreate = true
                let failure = error as? APIError ?? .decoding
                self.state = .failed("Не удалось создать диалог. " + failure.notice)
                return
            }
            try await self.readConversation()
        }
    }

    func openSession(_ id: String) {
        guard !working else { return }
        if id == settings.conversationID, conversation != nil, ready {
            hasQueuedNewChat = false
            return
        }
        var session = settings
        session.conversationID = id
        activate(session)
        refresh()
    }

    private func activate(_ session: DemoSettings) {
        session.saveSelection()
        settings = session
        conversation = nil
        replaceComposerText("")
        pendingMessage = nil
        outgoingPreview = nil
        localUserIDs.removeAll()
        historyNeedsRefresh = false
        retryCreate = false
        hasQueuedNewChat = false
        notice = nil
        uncertainPayment = loadUncertainPayment()
        draftChanges = []
    }

    func attach(_ context: ModelContext) {
        self.context = context
        guard pathMonitor == nil else { return }
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            let disconnected = path.status == .unsatisfied
            Task { @MainActor in
                guard let self else { return }
                let reconnected = self.offline && !disconnected
                self.offline = disconnected
                if reconnected { self.refresh() }
            }
        }
        monitor.start(queue: DispatchQueue(label: "com.vadarod.bubi.connectivity"))
        pathMonitor = monitor
    }

    func connect(_ candidate: DemoSettings, createdDialog: (String) -> Void) async throws {
        guard candidate.url != nil, !candidate.token.isEmpty else { throw APIError.settings }
        guard !isConnecting, !busy || refreshTask != nil else { throw APIError.operationInProgress }
        isConnecting = true
        defer { isConnecting = false }
        historySyncTask?.cancel()

        if let refreshTask {
            refreshTask.cancel()
            await refreshTask.value
        }

        var verified = candidate
        let api = APIClient(settings: verified)
        if verified.conversationID.isEmpty {
            let created = try await api.request(["conversations"], body: Data("{}".utf8))
            verified.conversationID = try created.decode(APIClient.NewConversation.self).conversationId
            createdDialog(verified.conversationID)
        }
        let (fresh, result) = try await loadConversation(using: verified)
        try verified.save()
        let firstConnection = settings.token.isEmpty || settings.url == nil
        let composer = (input, inputMode)
        activate(verified)
        if firstConnection { replaceComposerText(composer.0, inputMode: composer.1) }
        applyConversation(fresh, result: result)
        state = .loaded
    }

    func refresh() {
        guard !isConnecting else { return }
        guard !settings.token.isEmpty, settings.url != nil else { state = .idle; return }
        guard !busy, !retryCreate else { return }
        run(isRefresh: true) { try await self.readConversation() }
    }

    private func readConversation() async throws {
        let api = APIClient(settings: settings)
        if settings.conversationID.isEmpty {
            let reply = try await api.request(["conversations"], body: Data("{}".utf8))
            try Task.checkCancellation()
            settings.conversationID = try reply.decode(APIClient.NewConversation.self).conversationId
            settings.saveSelection()
        }
        let previous: (conversation: Conversation, bytes: Data)?
        if let conversation, let snapshot, snapshot.key == settings.cacheKey {
            previous = (conversation, snapshot.bytes)
        } else {
            previous = nil
        }
        let (fresh, result) = try await loadConversation(using: settings, reusing: previous)
        try Task.checkCancellation()
        applyConversation(fresh, result: result)
    }

    private func loadConversation(
        using session: DemoSettings,
        reusing previous: (conversation: Conversation, bytes: Data)? = nil
    ) async throws -> (Conversation, APIClient.Reply) {
        let result = try await APIClient(settings: session).request(["conversations", session.conversationID])
        try Task.checkCancellation()
        if let previous, previous.conversation.conversationId == session.conversationID,
           previous.bytes == result.bytes {
            return (previous.conversation, result)
        }
        let fresh = try await Task.detached(priority: .userInitiated) {
            try result.decode(Conversation.self)
        }.value
        try Task.checkCancellation()
        guard fresh.conversationId.caseInsensitiveCompare(session.conversationID) == .orderedSame else { throw APIError.decoding }
        return (fresh, result)
    }

    private func applyConversation(_ fresh: Conversation, result: APIClient.Reply) {
        if settings.conversationID != fresh.conversationId {
            settings.conversationID = fresh.conversationId
            try? settings.save()
        }
        historyNeedsRefresh = false
        let cacheKey = settings.cacheKey
        let snapshotChanged = snapshot?.key != cacheKey || snapshot?.bytes != result.bytes
        if snapshotChanged {
            conversation = fresh
            snapshot = (key: cacheKey, bytes: result.bytes)
        }
        uncertainPayment = loadUncertainPayment()
        if let ref = uncertainPayment,
           let message = fresh.messages.last(where: { message in
               guard case let .status(status) = message.payload else { return false }
               return status.draftId == ref.draftId && status.version == ref.version
           }),
           case let .status(status) = message.payload,
           status.status != "processing" {
            if case let .text(body)? = savedPayment(ref) { clearComposer(after: body) }
            clearPayment(ref)
            setUncertainPayment(nil)
            pendingMessage = nil
            notice = "Статус платежа обновлён."
        }
        if simulation != result.simulation { simulation = result.simulation }
        guard snapshotChanged else { return }
        rememberCurrentChat()
        if let saved = cache() {
            if saved.bytes != result.bytes {
                saved.bytes = result.bytes
                try? context?.save()
            }
        } else {
            context?.insert(HistoryCache(key: settings.cacheKey, bytes: result.bytes))
            try? context?.save()
        }
    }

    private func cache() -> HistoryCache? {
        let key = settings.cacheKey
        return try? context?.fetch(FetchDescriptor<HistoryCache>(predicate: #Predicate { $0.key == key })).first
    }

    private func run(_ phase: State = .loading, isRefresh: Bool = false,
                     _ operation: @escaping @MainActor () async throws -> Void) {
        historySyncTask?.cancel()
        historySyncTask = nil
        let previous = state
        busy = true
        state = phase
        let task = Task {
            defer {
                if isRefresh { refreshTask = nil }
                busy = false
            }

            do {
                try Task.checkCancellation()
                try await operation()
                try Task.checkCancellation()
                if state == phase { state = isRefresh ? .loaded : .success }
            } catch {
                if Task.isCancelled {
                    state = previous
                    return
                }
                let error = error as? APIError ?? .decoding
                switch error {
                case .unauthorized, .notFound:
                    if let saved = cache() { context?.delete(saved); try? context?.save() }
                    conversation = nil
                    pendingMessage = nil
                case .unreachable, .network, .offline, .timeout:
                    guard conversation == nil else { break }
                    let cacheKey = settings.cacheKey
                    if let bytes = cache()?.bytes {
                        let restored = await Task.detached(priority: .userInitiated) {
                            try? JSONDecoder().decode(Conversation.self, from: bytes)
                        }.value
                        guard !Task.isCancelled else {
                            state = previous
                            return
                        }
                        if conversation == nil, settings.cacheKey == cacheKey { conversation = restored }
                    }
                default: break
                }
                state = .failed(error.notice)
            }
        }
        if isRefresh { refreshTask = task }
    }

    private func syncHistoryAfterReply() {
        historySyncTask = Task { [weak self] in
            do {
                try await Task.sleep(for: .milliseconds(300))
                try await self?.readConversation()
            } catch {
                if !Task.isCancelled { self?.historyNeedsRefresh = true }
            }
        }
    }

    private enum PaymentAttempt: Codable, Sendable {
        case button(APIClient.Decision)
        case text(APIClient.Outgoing)
    }

    private var uncertainPaymentKey: String { "uncertainPayment." + settings.cacheKey }

    private func loadUncertainPayment() -> APIClient.DraftRef? {
        guard let data = UserDefaults.standard.data(forKey: uncertainPaymentKey),
              let ref = try? JSONDecoder().decode(APIClient.DraftRef.self, from: data),
              savedPayment(ref) != nil else { return nil }
        return ref
    }

    private func setUncertainPayment(_ ref: APIClient.DraftRef?) {
        uncertainPayment = ref
        if let ref, let data = try? JSONEncoder().encode(ref) {
            UserDefaults.standard.set(data, forKey: uncertainPaymentKey)
        } else {
            UserDefaults.standard.removeObject(forKey: uncertainPaymentKey)
        }
    }

    private func paymentKey(_ ref: APIClient.DraftRef) -> String {
        "paymentAttempt." + settings.cacheKey + "." + ref.draftId + "." + String(ref.version)
    }

    private func savedPayment(_ ref: APIClient.DraftRef) -> PaymentAttempt? {
        guard let data = UserDefaults.standard.data(forKey: paymentKey(ref)) else { return nil }
        return try? JSONDecoder().decode(PaymentAttempt.self, from: data)
    }

    private func savePayment(_ attempt: PaymentAttempt, ref: APIClient.DraftRef) {
        guard let data = try? JSONEncoder().encode(attempt) else { return }
        UserDefaults.standard.set(data, forKey: paymentKey(ref))
    }

    func replaceComposerText(_ text: String, inputMode: APIClient.Outgoing.InputMode = .text) {
        self.inputMode = inputMode
        input = text
    }

    private func clearComposer(after body: APIClient.Outgoing) {
        if inputMode == body.inputMode && input.trimmingCharacters(in: .whitespacesAndNewlines) == body.text {
            replaceComposerText("")
        }
    }

    func send() {
        let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !working, ready, !awaitingPayment, !text.isEmpty else { return }
        let ref = inputMode == .text ? APIClient.DraftRef.forReply(text, draft: conversation?.activeDraft) : nil
        if let ref, let previous = savedPayment(ref) {
            if case let .text(body) = previous, body.text == text {
                submit(body)
            } else {
                notice = "Сначала повторите исходное решение по этому черновику."
            }
            return
        }
        let body = pendingMessage.flatMap { $0.text == text && $0.inputMode == inputMode ? $0 : nil }
            ?? APIClient.Outgoing(clientMessageId: UUID(), text: text, draftRef: ref, inputMode: inputMode)
        submit(body)
    }

    func retry() {
        guard !working, !offline else { return }
        if retryCreate { newChat() }
        else if awaitingPayment { refresh() }
        else if let pendingMessage { submit(pendingMessage) }
        else { refresh() }
    }

    var canRetryBankRead: Bool {
        !working && ready && !awaitingPayment
            && input.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    func retryBankRead() {
        guard canRetryBankRead else { return }
        replaceComposerText("Повтори запрос")
        send()
    }

    private func submit(_ body: APIClient.Outgoing) {
        let previous = conversation?.activeDraft
        if let ref = body.draftRef { savePayment(.text(body), ref: ref) }
        draftChanges = []
        pendingMessage = body
        notice = nil
        outgoingPreview = Message(localID: body.clientMessageId.uuidString, text: body.text)
        clearComposer(after: body)
        run(.sending) {
            var receivedReply = false
            do {
                let message = try await self.sendRequest(body)
                if let ref = body.draftRef {
                    if case .clarification = message.payload { self.clearPayment(ref) }
                    else { self.finishPayment(message, ref: ref) }
                }
                self.accept(message, sent: body)
                receivedReply = true
            } catch let APIError.staleDraft(current, text) {
                if let ref = body.draftRef { self.clearPayment(ref) }
                self.restoreComposer(after: body)
                self.showConflict(current, previous: previous, text: text)
            } catch APIError.server(409, let text) {
                if let ref = body.draftRef { self.clearPayment(ref) }
                self.restoreComposer(after: body)
                self.notice = APIError.server(409, text).notice
            } catch {
                self.restoreComposer(after: body)
                if let failure = error as? APIError,
                   failure.needsPaymentReconciliation, let ref = body.draftRef {
                    self.setUncertainPayment(ref)
                }
                throw error
            }
            self.pendingMessage = nil
            // A successful POST already delivered the response. A slow or failed GET
            // should not turn it into a failed send or replay the POST.
            self.state = .success
            if receivedReply && body.draftRef == nil {
                self.syncHistoryAfterReply()
                return
            }
            do {
                try await self.readConversation()
            } catch is CancellationError {
                return
            } catch {
                self.historyNeedsRefresh = true
            }
        }
    }

    private func restoreComposer(after body: APIClient.Outgoing) {
        outgoingPreview = nil
        if input.isEmpty { replaceComposerText(body.text, inputMode: body.inputMode) }
    }

    private func accept(_ reply: Message, sent body: APIClient.Outgoing) {
        outgoingPreview = nil
        let saved = conversation?.messages ?? []
        guard !saved.contains(where: { $0.id == reply.id }) else { return }
        let localID = body.clientMessageId.uuidString
        if let trace = reply.traceId { localUserIDs[trace] = localID }
        var activeDraft = conversation?.activeDraft
        switch reply.payload {
        case let .draft(draft): activeDraft = draft
        case let .status(status) where status.draftId == activeDraft?.draftId && status.status != "processing":
            activeDraft = nil
        default: break
        }
        let user = Message(localID: localID, text: body.text, traceId: reply.traceId)
        conversation = Conversation(
            conversationId: settings.conversationID, messages: saved + [user, reply], activeDraft: activeDraft
        )
        snapshot = nil
    }

    private func sendRequest(_ body: APIClient.Outgoing) async throws -> Message {
        try await APIClient(settings: settings).request(
            ["conversations", settings.conversationID, "messages"],
            body: JSONEncoder().encode(body)
        ).decode(Message.self)
    }

    private func clearPayment(_ ref: APIClient.DraftRef) {
        UserDefaults.standard.removeObject(forKey: paymentKey(ref))
    }

    private func finishPayment(_ message: Message, ref: APIClient.DraftRef) {
        if case let .status(status) = message.payload, status.status != "processing" {
            clearPayment(ref)
        }
    }

    func requestSms(for draft: Draft) async throws -> APIClient.SmsChallenge {
        try await APIClient(settings: settings).requestSms(draftId: draft.draftId, version: draft.version)
    }

    func decide(_ decision: String, on draft: Draft, challengeId: UUID? = nil, code: String? = nil) {
        guard !working, ready, !awaitingPayment,
              let active = conversation?.activeDraft, active.draftId == draft.draftId,
              active.version == draft.version,
              conversation?.actions(for: active).contains(decision) == true else { return }
        let ref = APIClient.DraftRef(draftId: draft.draftId, version: draft.version)
        if let attempt = savedPayment(ref) {
            guard case let .button(body) = attempt, body.decision == decision else {
                notice = "Сначала повторите исходное решение по этому черновику."
                return
            }
            performPayment(attempt, ref: ref, checking: nil, reconcile: true,
                           challengeId: challengeId, code: code)
        } else {
            let attempt = PaymentAttempt.button(.init(actionId: UUID(), version: ref.version, decision: decision))
            performPayment(attempt, ref: ref, checking: nil, challengeId: challengeId, code: code)
        }
    }

    func retryPayment(_ message: Message) {
        guard !working, !offline, message.allowedActions.contains("retry"),
              case let .status(status) = message.payload, status.status == "processing",
              let version = status.version else { return }
        let ref = APIClient.DraftRef(draftId: status.draftId, version: version)
        guard uncertainPayment == nil || uncertainPayment == ref else { return }
        guard let attempt = savedPayment(ref) else {
            notice = "Повторите решение на устройстве, с которого отправили платёж."
            return
        }
        performPayment(attempt, ref: ref, checking: message.id)
    }

    func reconcilePayment() {
        guard !working, !offline, let ref = uncertainPayment, let attempt = savedPayment(ref) else { return }
        performPayment(attempt, ref: ref, checking: nil, reconcile: true)
    }

    private func showConflict(_ current: Draft, previous: Draft?, text: String?) {
        notice = text ?? "Черновик изменился. Проверьте актуальные реквизиты."
        draftChanges = previous.map { current.changes(from: $0) } ?? []
    }

    private func performPayment(_ attempt: PaymentAttempt, ref: APIClient.DraftRef,
                                checking messageID: String?, reconcile: Bool = false,
                                challengeId: UUID? = nil, code: String? = nil) {
        let previous = conversation?.activeDraft
        draftChanges = []
        savePayment(attempt, ref: ref)
        notice = nil
        run(.processing) {
            if reconcile || messageID != nil {
                try await self.readConversation()
                guard self.savedPayment(ref) != nil, let fresh = self.conversation else { return }
                let latest = fresh.messages.last { message in
                    guard case let .status(status) = message.payload else { return false }
                    return status.draftId == ref.draftId && status.version == ref.version
                }
                if let latest, case let .status(status) = latest.payload {
                    if status.status != "processing" {
                        self.clearPayment(ref)
                        self.setUncertainPayment(nil)
                        self.notice = latest.text
                        return
                    }
                    guard latest.allowedActions.contains("retry"), messageID == nil || messageID == latest.id else {
                        self.notice = "Банк обрабатывает поручение. Обновите статус позже."
                        return
                    }
                } else {
                    let decision: String
                    switch attempt {
                    case let .button(body): decision = body.decision
                    case let .text(body):
                        decision = body.text.trimmingCharacters(in: .whitespacesAndNewlines).lowercased().hasPrefix("нет") ? "cancel" : "confirm"
                    }
                    guard messageID == nil, let active = fresh.activeDraft,
                          active.draftId == ref.draftId, active.version == ref.version,
                          fresh.actions(for: active).contains(decision) else {
                        self.clearPayment(ref)
                        self.setUncertainPayment(nil)
                        self.pendingMessage = nil
                        self.notice = "Действие больше недоступно. Проверьте актуальный черновик."
                        return
                    }
                }
            }

            do {
                let reply: Message
                switch attempt {
                case let .button(body):
                    var decision = body
                    decision.challengeId = challengeId
                    decision.code = code
                    reply = try await APIClient(settings: self.settings).request(
                        ["drafts", ref.draftId, "decision"], body: JSONEncoder().encode(decision)
                    ).decode(Message.self)
                case let .text(body):
                    reply = try await self.sendRequest(body)
                    self.pendingMessage = nil
                    self.clearComposer(after: body)
                }
                self.finishPayment(reply, ref: ref)
                self.setUncertainPayment(nil)
                self.notice = reply.text
            } catch let APIError.staleDraft(current, text) {
                self.clearPayment(ref)
                self.setUncertainPayment(nil)
                self.pendingMessage = nil
                self.showConflict(current, previous: previous, text: text)
            } catch APIError.server(409, let text) {
                self.clearPayment(ref)
                self.setUncertainPayment(nil)
                self.pendingMessage = nil
                self.notice = text ?? "Черновик изменился. Проверьте актуальные реквизиты."
            } catch APIError.server(let status, let text) where [400, 410, 422, 429].contains(status) {
                guard case let .button(body) = attempt, body.decision == "confirm" else {
                    throw APIError.server(status, text)
                }
                // The server rejected the SMS confirmation before recording a payment decision.
                self.clearPayment(ref)
                self.setUncertainPayment(nil)
                self.notice = APIError.server(status, text).notice
            } catch let error as APIError where error.needsPaymentReconciliation {
                self.setUncertainPayment(ref)
                throw error
            }
            try await self.readConversation()
        }
    }
}
