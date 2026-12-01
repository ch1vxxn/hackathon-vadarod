import Foundation
import Observation
import SwiftData
import OSLog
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
    var state = State.setup
    var conversation: Conversation?
    var simulation = false
    var notice: String?
    private var context: ModelContext?
    private var pendingMessage: APIClient.Outgoing?
    private var pendingDecision: (id: String, body: APIClient.Decision)?
    private var busy = false
    private var needsRefresh = false
    private var pathMonitor: NWPathMonitor?
    private(set) var offline = false
    private(set) var sessions: [ChatSession] = []
    private static let sessionsKey = "chatSessions.v1"
    var ready: Bool { !offline && (state == .content || state == .empty) }
    var hasPendingMessage: Bool { pendingMessage != nil }
    var working: Bool { busy }

    init() {
        if let data = UserDefaults.standard.data(forKey: Self.sessionsKey) {
            sessions = (try? JSONDecoder().decode([ChatSession].self, from: data)) ?? []
        }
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
        rememberCurrentChat()
        settings.conversationID = ""
        try? settings.save()
        conversation = nil
        input = ""
        pendingMessage = nil
        notice = nil
        state = .empty
        refresh()
    }

    func openSession(_ id: String) {
        if id == settings.conversationID, conversation != nil { return }
        rememberCurrentChat()
        settings.conversationID = id
        try? settings.save()
        conversation = nil
        input = ""
        notice = nil
        state = .loading
        refresh()
    }

    func attach(_ context: ModelContext) {
        self.context = context
        guard pathMonitor == nil else { return }
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            let disconnected = path.status == .unsatisfied
            Task { @MainActor in self?.offline = disconnected }
        }
        monitor.start(queue: DispatchQueue(label: "com.vadarod.bubi.connectivity"))
        pathMonitor = monitor
    }

    func connect(_ newSettings: DemoSettings) throws {
        guard !busy, newSettings.url != nil, !newSettings.token.isEmpty else { throw APIError.settings }
        try newSettings.save()
        settings = newSettings
        conversation = nil
        input = ""
        pendingMessage = nil
        pendingDecision = nil
        simulation = false
        notice = nil
        state = .setup
        refresh()
    }

    func refresh() {
        guard !settings.token.isEmpty, settings.url != nil else { state = .setup; return }
        guard !busy else { needsRefresh = true; return }
        run { try await self.readConversation() }
    }

    private func readConversation() async throws {
        let api = APIClient(settings: settings)
        if settings.conversationID.isEmpty {
            let reply = try await api.request(["conversations"], body: Data("{}".utf8))
            settings.conversationID = try reply.decode(APIClient.NewConversation.self).conversationId
            try settings.save()
        }
        let result = try await api.request(["conversations", settings.conversationID])
        let fresh = try result.decode(Conversation.self)
        guard fresh.conversationId == settings.conversationID else { throw APIError.decoding }
        conversation = fresh
        simulation = result.simulation
        state = fresh.messages.isEmpty ? .empty : .content
        rememberCurrentChat()
        if let saved = cache() { saved.bytes = result.bytes }
        else { context?.insert(HistoryCache(key: settings.cacheKey, bytes: result.bytes)) }
        try? context?.save()
    }

    private func cache() -> HistoryCache? {
        let key = settings.cacheKey
        return try? context?.fetch(FetchDescriptor<HistoryCache>(predicate: #Predicate { $0.key == key })).first
    }

    private func run(_ operation: @escaping @MainActor () async throws -> Void) {
        busy = true
        state = .loading
        Task {
            do { try await operation() }
            catch {
                let error = error as? APIError ?? .decoding
                switch error {
                case .unauthorized, .notFound:
                    if let saved = cache() { context?.delete(saved); try? context?.save() }
                    conversation = nil
                    pendingMessage = nil
                case .network, .offline, .timeout:
                    guard conversation == nil else { break }
                    if let saved = cache() { conversation = try? JSONDecoder().decode(Conversation.self, from: saved.bytes) }
                default: break
                }
                state = .failed(error.notice)
            }
            busy = false
            if needsRefresh { needsRefresh = false; refresh() }
        }
    }

    func send() {
        let text = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !busy, ready, !text.isEmpty else { return }
        let body = pendingMessage.flatMap { $0.text == text ? $0 : nil } ?? APIClient.Outgoing(clientMessageId: UUID(), text: text)
        submit(body)
    }

    func retry() {
        guard !busy, !offline else { return }
        if let pendingMessage { submit(pendingMessage) }
        else { refresh() }
    }

    private func submit(_ body: APIClient.Outgoing) {
        pendingMessage = body
        notice = nil
        run {
            do {
                let reply = try await APIClient(settings: self.settings).request(["conversations", self.settings.conversationID, "messages"], body: JSONEncoder().encode(body))
                _ = try reply.decode(Message.self)
                if self.input.trimmingCharacters(in: .whitespacesAndNewlines) == body.text { self.input = "" }
            } catch let error as APIError {
                guard case .server(409, _) = error else { throw error }
                self.notice = error.notice
            }
            self.pendingMessage = nil
            try await self.readConversation()
        }
    }

    func decide(_ decision: String, on draft: Draft) {
        guard !busy, ready, conversation?.activeDraft == draft,
              conversation?.actions(for: draft).contains(decision) == true else { return }
        let previous = pendingDecision
        let same = previous?.id == draft.draftId && previous?.body.version == draft.version && previous?.body.decision == decision
        let body = (same ? previous?.body : nil) ?? APIClient.Decision(actionId: UUID(), version: draft.version, decision: decision)
        pendingDecision = (draft.draftId, body)
        notice = nil
        run {
            do {
                let reply = try await APIClient(settings: self.settings).request(["drafts", draft.draftId, "decision"], body: JSONEncoder().encode(body))
                let message = try reply.decode(Message.self)
                self.notice = message.text
                self.pendingDecision = nil
                if decision == "confirm", case let .status(status) = message.payload {
                    Logger(subsystem: "com.vadarod.bubi", category: "Confirmation").info("event=confirmed documentId=\(status.documentId.map(String.init) ?? "—", privacy: .private) confirmedAt=\(Date().ISO8601Format(), privacy: .public)")
                }
            } catch APIError.server(409, let text) {
                self.pendingDecision = nil
                self.notice = text ?? "Черновик изменился. Проверьте реквизиты ещё раз."
            } catch {
                self.notice = "Решение требует сверки. Обновите диалог перед повтором."
                throw error
            }
            try await self.readConversation()
        }
    }
}
