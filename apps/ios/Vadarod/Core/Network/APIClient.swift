import Foundation

enum APIError: Error {
    case settings, operationInProgress, decoding, network, offline, timeout, insecureConnection, unauthorized, notFound, server(Int, String?)

    case staleDraft(Draft, String?)

    var needsPaymentReconciliation: Bool {
        switch self {
        case .network, .offline, .timeout, .decoding, .server(500...599, _): true
        default: false
        }
    }

    var notice: String {
        switch self {
        case .settings: "Проверьте адрес демо-сервера и токен в настройках."
        case .operationInProgress: "Дождитесь завершения отправки или операции с черновиком и повторите подключение."
        case .unauthorized: "Демо-сессия истекла. Обновите токен в настройках."
        case .notFound: "Диалог или черновик недоступен. Проверьте сессию и ID."
        case let .staleDraft(_, text): text ?? "Черновик изменился. Проверьте актуальные реквизиты."
        case .decoding: "Сервер вернул ответ, который не удалось прочитать."
        case .network: "Связь прервалась. Проверьте подключение и повторите."
        case .offline: "Нет сети. Проверьте подключение."
        case .insecureConnection: "iOS заблокировала HTTP-подключение к этому адресу. Проверьте адрес демо-сервера или используйте HTTPS."
        case .timeout: "Сервер не ответил вовремя."
        case let .server(500...599, text): text ?? "Сервер временно недоступен."
        case let .server(409, text): text ?? "Этот clientMessageId уже использован с другими параметрами."
        case let .server(_, text): text ?? "Сервер не смог обработать запрос."
        }
    }
}

struct APIClient: Sendable {
    private static let getSession = makeSession(idleTimeout: 15, resourceTimeout: 30)
    private static let postSession = makeSession(idleTimeout: 45, resourceTimeout: 90)

    let settings: DemoSettings

    private static func makeSession(idleTimeout: TimeInterval, resourceTimeout: TimeInterval) -> URLSession {
        let configuration = URLSessionConfiguration.default
        configuration.timeoutIntervalForRequest = idleTimeout
        configuration.timeoutIntervalForResource = resourceTimeout
        return URLSession(configuration: configuration)
    }

    struct Reply: Sendable {
        let bytes: Data
        let simulation: Bool
        func decode<T: Decodable>(_ type: T.Type) throws -> T {
            do { return try JSONDecoder().decode(type, from: bytes) } catch { throw APIError.decoding }
        }
    }
    struct NewConversation: Decodable { let conversationId: String }
    struct DraftRef: Codable, Equatable, Sendable {
        let draftId: String
        let version: Int

        static func forReply(_ text: String, draft: Draft?) -> Self? {
            guard let draft, draft.status == nil || draft.status == "pending_confirmation" else { return nil }
            let command = text.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
            let normalized = command.replacingOccurrences(of: "[.!]+$", with: "", options: .regularExpression)
                .trimmingCharacters(in: .whitespacesAndNewlines)
            let commands = ["да", "да, подтверждаю", "подтверждаю", "нет", "нет, отменяю"]
            guard commands.contains(normalized) else { return nil }
            return Self(draftId: draft.draftId, version: draft.version)
        }
    }

    struct Outgoing: Codable, Sendable {
        enum InputMode: String, Codable, Sendable {
            case text, voice
        }

        let clientMessageId: UUID
        let text: String
        let draftRef: DraftRef?
        private(set) var channel = "IOS"
        let inputMode: InputMode

        init(clientMessageId: UUID, text: String, draftRef: DraftRef?, inputMode: InputMode = .text) {
            self.clientMessageId = clientMessageId
            self.text = text
            self.inputMode = inputMode
            self.draftRef = inputMode == .text ? draftRef : nil
        }
    }

    struct Decision: Codable, Sendable {
        let actionId: UUID
        let version: Int
        let decision: String
        private(set) var channel = "IOS"

        init(actionId: UUID, version: Int, decision: String) {
            self.actionId = actionId
            self.version = version
            self.decision = decision
        }
    }

    func request(_ path: [String], body: Data? = nil) async throws -> Reply {
        guard let base = settings.url, !settings.token.isEmpty else { throw APIError.settings }
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_~."))
        let segments = try path.map { part in
            guard !part.isEmpty, part != ".", part != "..", let escaped = part.addingPercentEncoding(withAllowedCharacters: allowed)
            else { throw APIError.settings }
            return escaped
        }
        guard var components = URLComponents(url: base, resolvingAgainstBaseURL: false) else { throw APIError.settings }
        let prefix = components.percentEncodedPath.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        components.percentEncodedPath = "/" + ([prefix].filter { !$0.isEmpty } + segments).joined(separator: "/")
        guard let url = components.url else { throw APIError.settings }
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: body == nil ? 15 : 45)
        request.httpMethod = body == nil ? "GET" : "POST"
        request.httpBody = body
        request.setValue("Bearer " + settings.token, forHTTPHeaderField: "Authorization")
        request.setValue(UUID().uuidString, forHTTPHeaderField: "X-Request-ID")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let bytes: Data
        let response: URLResponse
        let session = body == nil ? Self.getSession : Self.postSession
        do { (bytes, response) = try await session.data(for: request) }
        catch let error as URLError where error.code == .appTransportSecurityRequiresSecureConnection { throw APIError.insecureConnection }
        catch let error as URLError where error.code == .timedOut { throw APIError.timeout }
        catch let error as URLError where error.code == .notConnectedToInternet { throw APIError.offline }
        catch { throw APIError.network }
        guard let http = response as? HTTPURLResponse else { throw APIError.network }
        switch http.statusCode {
        case 200...299: return Reply(bytes: bytes, simulation: http.value(forHTTPHeaderField: "X-BUBI-Simulation") == "fixtures")
        case 401: throw APIError.unauthorized
        case 403, 404: throw APIError.notFound
        default:
            if http.statusCode == 409,
               let message = try? JSONDecoder().decode(Message.self, from: bytes),
               case let .error(problem) = message.payload, let current = problem.currentDraft {
                throw APIError.staleDraft(current, message.text)
            }
            struct ErrorText: Decodable { let text: String }
            let message = try? JSONDecoder().decode(ErrorText.self, from: bytes)
            throw APIError.server(http.statusCode, message?.text)
        }
    }
}
