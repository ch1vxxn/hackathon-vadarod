import Foundation
import OSLog

enum APIError: Error {
    case unreachable, settings, operationInProgress, decoding, network, offline, timeout, insecureConnection, unauthorized, notFound, server(Int, String?)

    case staleDraft(Draft, String?)

    var needsPaymentReconciliation: Bool {
        switch self {
        case .unreachable, .network, .offline, .timeout, .decoding, .server(500...599, _): true
        default: false
        }
    }

    var notice: String {
        switch self {
        case .unreachable:
            DemoSettings.allowsConnectionEditing
                ? "Сервер недоступен. Проверьте адрес компьютера с B9, порт и доступ к локальной сети."
                : "Сервер недоступен. Проверьте подключение и повторите."
        case .settings:
            DemoSettings.allowsConnectionEditing
                ? "Проверьте адрес демо-сервера и токен в настройках."
                : "Подключение пока недоступно."
        case .operationInProgress: "Дождитесь завершения отправки или операции с черновиком и повторите подключение."
        case .unauthorized:
            DemoSettings.allowsConnectionEditing
                ? "Демо-сессия истекла. Обновите токен в настройках."
                : "Сеанс истёк. Обратитесь к администратору."
        case .notFound: "Диалог или черновик недоступен. Проверьте сессию и ID."
        case let .staleDraft(_, text): text ?? "Черновик изменился. Проверьте актуальные реквизиты."
        case .decoding: "Сервер вернул ответ, который не удалось прочитать."
        case .network: "Связь прервалась. Проверьте подключение и повторите."
        case .offline: "Нет сети. Проверьте подключение."
        case .insecureConnection:
            DemoSettings.allowsConnectionEditing
                ? "iOS заблокировала HTTP-подключение к этому адресу. Проверьте адрес демо-сервера или используйте HTTPS."
                : "iOS заблокировала подключение к серверу. Обратитесь к администратору."
        case .timeout: "Сервер не ответил вовремя."
        case let .server(500...599, text): text ?? "Сервер временно недоступен."
        case let .server(409, text): text ?? "Этот clientMessageId уже использован с другими параметрами."
        case let .server(_, text): text ?? "Сервер не смог обработать запрос."
        }
    }
}

struct APIClient: Sendable {
    private static let log = Logger(subsystem: "com.vadarod.bubi", category: "API")
    private static let getSession = makeSession(idleTimeout: 15, resourceTimeout: 30)
    private static let postSession = makeSession(idleTimeout: 45, resourceTimeout: 90)

    let settings: DemoSettings

    private static func makeSession(idleTimeout: TimeInterval, resourceTimeout: TimeInterval) -> URLSession {
        let configuration = URLSessionConfiguration.default
        configuration.waitsForConnectivity = false
        configuration.timeoutIntervalForRequest = idleTimeout
        configuration.timeoutIntervalForResource = resourceTimeout
        return URLSession(configuration: configuration)
    }

    struct Reply: Sendable {
        let bytes: Data
        let simulation: Bool
        let route: String
        func decode<T: Decodable>(_ type: T.Type) throws -> T {
            do { return try JSONDecoder().decode(type, from: bytes) } catch {
                APIClient.log.error("Decode failed: \(route, privacy: .public), model \(String(describing: type), privacy: .public)")
                throw APIError.decoding
            }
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
        var challengeId: UUID? = nil
        var code: String? = nil
        private(set) var channel = "IOS"

        init(actionId: UUID, version: Int, decision: String) {
            self.actionId = actionId
            self.version = version
            self.decision = decision
        }
    }

    struct SmsRequest: Encodable { let version: Int }

    struct SmsChallenge: Decodable, Sendable {
        let challengeId: UUID
        let maskedPhone: String
        let expiresAt: String
        let resendAt: String
        let demo: Bool

        func date(_ value: String) -> Date {
            let formatter = ISO8601DateFormatter()
            formatter.formatOptions.insert(.withFractionalSeconds)
            return formatter.date(from: value) ?? ISO8601DateFormatter().date(from: value) ?? .distantPast
        }
    }

    func requestSms(draftId: String, version: Int) async throws -> SmsChallenge {
        let body = try JSONEncoder().encode(SmsRequest(version: version))
        return try await request(["drafts", draftId, "sms"], body: body).decode(SmsChallenge.self)
    }

    func documents(offset: Int, limit: Int) async throws -> [BankDocument] {
        guard let base = settings.url, !settings.token.isEmpty else { throw APIError.settings }
        guard let clientID = Self.bankClientID(in: settings.token) else { throw APIError.unauthorized }
        guard var bank = URLComponents(url: base, resolvingAgainstBaseURL: false) else {
            throw APIError.settings
        }
        let prefix = bank.percentEncodedPath.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let components = prefix.split(separator: "/")
        guard components.suffix(2).elementsEqual(["bubi", "v1"]) else { throw APIError.settings }
        bank.percentEncodedPath = "/" + (components.dropLast(2).map(String.init) + ["api", "v1"]).joined(separator: "/")
        let page = try await request(["clients", String(clientID), "documents"], endpoint: bank, query: [
            URLQueryItem(name: "offset", value: String(offset)),
            URLQueryItem(name: "limit", value: String(limit))
        ])
        return try page.decode([BankDocument].self)
    }

    // The subject selects a URL only. B9 verifies the JWT and enforces document ownership.
    private static func bankClientID(in token: String) -> Int64? {
        struct Claims: Decodable { let sub: String }
        let parts = token.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 3 else { return nil }
        var encoded = parts[1].replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        encoded += String(repeating: "=", count: (4 - encoded.utf8.count % 4) % 4)
        guard let data = Data(base64Encoded: encoded),
              let claims = try? JSONDecoder().decode(Claims.self, from: data),
              let owner = Int64(claims.sub), owner > 0 else { return nil }
        return owner
    }

    func request(_ path: [String], body: Data? = nil) async throws -> Reply {
        guard let base = settings.url, !settings.token.isEmpty,
              let endpoint = URLComponents(url: base, resolvingAgainstBaseURL: false) else {
            throw APIError.settings
        }
        return try await request(path, body: body, endpoint: endpoint)
    }

    private func request(_ path: [String], body: Data? = nil, endpoint: URLComponents,
                         query: [URLQueryItem] = []) async throws -> Reply {
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_~."))
        let segments = try path.map { part in
            guard !part.isEmpty, part != ".", part != "..", let escaped = part.addingPercentEncoding(withAllowedCharacters: allowed)
            else { throw APIError.settings }
            return escaped
        }
        var components = endpoint
        let prefix = components.percentEncodedPath.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        components.percentEncodedPath = "/" + ([prefix].filter { !$0.isEmpty } + segments).joined(separator: "/")
        if !query.isEmpty { components.queryItems = query }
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
        // Only log endpoint templates. IDs are hashed by OSLog; no URL, payload or headers.
        let route = "/" + path.enumerated().map { $0.offset == 1 ? ":id" : $0.element }.joined(separator: "/")
        let dialog = path.first == "conversations" && path.count > 1 ? path[1] : ""
        let method = request.httpMethod ?? ""
        let started = ContinuousClock.now
        Self.log.info("\(method, privacy: .public) \(route, privacy: .public) dialog=\(dialog, privacy: .private(mask: .hash))")
        defer {
            let duration = String(describing: started.duration(to: .now))
            Self.log.info("\(method, privacy: .public) \(route, privacy: .public) duration=\(duration, privacy: .public)")
        }
        do { (bytes, response) = try await session.data(for: request) }
        catch let error as URLError {
            Self.log.error("\(route, privacy: .public) URLSession error=\(error.code.rawValue, privacy: .public)")
            switch error.code {
            case .cancelled: throw CancellationError()
            case .appTransportSecurityRequiresSecureConnection: throw APIError.insecureConnection
            case .timedOut: throw APIError.timeout
            case .notConnectedToInternet: throw APIError.offline
            case .cannotFindHost, .cannotConnectToHost, .dnsLookupFailed: throw APIError.unreachable
            default: throw APIError.network
            }
        }
        guard let http = response as? HTTPURLResponse else { throw APIError.network }
        Self.log.info("\(route, privacy: .public) HTTP \(http.statusCode, privacy: .public)")
        if http.statusCode >= 400 {
            struct Failure: Decodable {
                struct Detail: Decodable { let code: String? }
                let data, error: Detail?
            }
            if let error = try? JSONDecoder().decode(Failure.self, from: bytes),
               let code = error.data?.code ?? error.error?.code,
               code.range(of: "^[A-Z][A-Z_]{1,63}$", options: .regularExpression) != nil {
                Self.log.error("\(route, privacy: .public) backend=\(code, privacy: .public)")
            }
        }
        switch http.statusCode {
        case 200...299: return Reply(bytes: bytes, simulation: http.value(forHTTPHeaderField: "X-BUBI-Simulation") == "fixtures", route: route)
        case 401: throw APIError.unauthorized
        case 403, 404: throw APIError.notFound
        default:
            if http.statusCode == 409,
               let message = try? JSONDecoder().decode(Message.self, from: bytes),
               case let .error(problem) = message.payload, let current = problem.currentDraft {
                throw APIError.staleDraft(current, message.text)
            }
            struct ErrorText: Decodable {
                struct Detail: Decodable { let message: String? }
                let text: String?
                let error: Detail?
            }
            let message = try? JSONDecoder().decode(ErrorText.self, from: bytes)
            throw APIError.server(http.statusCode, message?.text ?? message?.error?.message)
        }
    }
}
