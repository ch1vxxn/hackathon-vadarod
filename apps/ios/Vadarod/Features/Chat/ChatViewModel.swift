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
    enum State: Equatable { case setup, loading, empty, content, failed(String) }
    var settings = DemoSettings.load()
    var input = ""
    private var inputMode = APIClient.Outgoing.InputMode.text
    var state = State.setup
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
    private var busy = false
    private var isConnecting = false
    @ObservationIgnored private var refreshTask: Task<Void, Never>?
    private var needsRefresh = false
    private var pathMonitor: NWPathMonitor?
    private(set) var offline = false
    private(set) var sendingMessage = false
    private(set) var sessions: [ChatSession] = []
    private static let sessionsKey = "chatSessions.v1"
    var ready: Bool { !offline && (state == .content || state == .empty) }
    var hasPendingMessage: Bool { pendingMessage != nil }
    var working: Bool { busy || isConnecting }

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
        guard !id.isEmpty, let messages = conversation?.messages, !messages.isEmpty else { return }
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

    func newChat() {
        guard !working, !settings.token.isEmpty, settings.url != nil else { return }
        let previousState = state
        run {
            var session = self.settings
            do {
                let reply = try await APIClient(settings: session).request(["conversations"], body: Data("{}".utf8))
                session.conversationID = try reply.decode(APIClient.NewConversation.self).conversationId
                self.activate(session)
            } catch {
                self.state = previousState
                let error = error as? APIError ?? .decoding
                self.notice = "Не удалось создать диалог. " + error.notice
                return
            }
            try await self.readConversation()
        }
    }

    func openSession(_ id: String) {
        guard !working else { return }
        if id == settings.conversationID, conversation != nil { return }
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

    func connect(_ candidate: DemoSettings) async throws {
        guard candidate.url != nil, !candidate.token.isEmpty else { throw APIError.settings }
        guard !isConnecting, !busy || refreshTask != nil else { throw APIError.operationInProgress }
        isConnecting = true
        needsRefresh = false
        defer { isConnecting = false }

        if let refreshTask {
            refreshTask.cancel()
            await refreshTask.value
        }

        var verified = candidate
        let api = APIClient(settings: verified)
        if verified.conversationID.isEmpty {
            let created = try await api.request(["conversations"], body: Data("{}".utf8))
            verified.conversationID = try created.decode(APIClient.NewConversation.self).conversationId
        }
        let (fresh, result) = try await loadConversation(using: verified)
        try verified.save()
        activate(verified)
        applyConversation(fresh, result: result)
    }

    func refresh() {
        guard !isConnecting else { return }
        guard !settings.token.isEmpty, settings.url != nil else { state = .setup; return }
        guard !busy else { needsRefresh = true; return }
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
        state = fresh.messages.isEmpty ? .empty : .content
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

    private func run(isRefresh: Bool = false, _ operation: @escaping @MainActor () async throws -> Void) {
        let stateAfterCancellation: State = state == .loading
            ? .failed("Обновление диалога прервано. Повторите попытку.")
            : state
        busy = true
        state = .loading
        let task = Task {
            defer {
                if isRefresh { refreshTask = nil }
                busy = false
                if needsRefresh {
                    needsRefresh = false
                    refresh()
                }
            }

            do {
                try Task.checkCancellation()
                try await operation()
            } catch {
                if Task.isCancelled {
                    state = stateAfterCancellation
                    return
                }
                let error = error as? APIError ?? .decoding
                switch error {
                case .unauthorized, .notFound:
                    if let saved = cache() { context?.delete(saved); try? context?.save() }
                    conversation = nil
                    pendingMessage = nil
                case .network, .offline, .timeout:
                    guard conversation == nil else { break }
                    let cacheKey = settings.cacheKey
                    if let bytes = cache()?.bytes {
                        let restored = await Task.detached(priority: .userInitiated) {
                            try? JSONDecoder().decode(Conversation.self, from: bytes)
                        }.value
                        guard !Task.isCancelled else {
                            state = stateAfterCancellation
                            return
                        }
                        guard conversation == nil, settings.cacheKey == cacheKey else { return }
                        conversation = restored
                    }
                default: break
                }
                state = .failed(error.notice)
            }
        }
        if isRefresh { refreshTask = task }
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
        if awaitingPayment { refresh() }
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
        sendingMessage = true
        run {
            defer { self.sendingMessage = false }
            do {
                let message = try await self.sendRequest(body)
                if let ref = body.draftRef {
                    if case .clarification = message.payload { self.clearPayment(ref) }
                    else { self.finishPayment(message, ref: ref) }
                }
                self.clearComposer(after: body)
            } catch let APIError.staleDraft(current, text) {
                if let ref = body.draftRef { self.clearPayment(ref) }
                self.showConflict(current, previous: previous, text: text)
            } catch APIError.server(409, let text) {
                if let ref = body.draftRef { self.clearPayment(ref) }
                self.notice = APIError.server(409, text).notice
            } catch let error as APIError where error.needsPaymentReconciliation && body.draftRef != nil {
                self.setUncertainPayment(body.draftRef)
                throw error
            }
            self.pendingMessage = nil
            try await self.readConversation()
        }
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

    func decide(_ decision: String, on draft: Draft) {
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
            performPayment(attempt, ref: ref, checking: nil, reconcile: true)
        } else {
            let attempt = PaymentAttempt.button(.init(actionId: UUID(), version: ref.version, decision: decision))
            performPayment(attempt, ref: ref, checking: nil)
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
                                checking messageID: String?, reconcile: Bool = false) {
        let previous = conversation?.activeDraft
        draftChanges = []
        savePayment(attempt, ref: ref)
        notice = nil
        run {
            if reconcile {
                try await self.readConversation()
                guard self.savedPayment(ref) != nil else { return }
            }
            if let messageID {
                try await self.readConversation()
                guard let latest = self.conversation?.messages.first(where: { $0.id == messageID }),
                      case let .status(status) = latest.payload else {
                    self.notice = "Последний статус платежа недоступен. Обновите диалог."
                    return
                }
                guard status.status == "processing" else {
                    self.clearPayment(ref)
                    self.setUncertainPayment(nil)
                    return
                }
            }

            do {
                let reply: Message
                switch attempt {
                case let .button(body):
                    reply = try await APIClient(settings: self.settings).request(
                        ["drafts", ref.draftId, "decision"], body: JSONEncoder().encode(body)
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
            } catch let error as APIError where error.needsPaymentReconciliation {
                self.setUncertainPayment(ref)
                throw error
            }
            try await self.readConversation()
        }
    }
}
