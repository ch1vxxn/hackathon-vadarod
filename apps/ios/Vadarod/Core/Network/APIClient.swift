import Foundation

enum APIError: Error {
    case settings, decoding, network, offline, timeout, unauthorized, notFound, server(Int, String?)

    var notice: String {
        switch self {
        case .settings: "Проверьте адрес демо-сервера и токен в настройках."
        case .unauthorized: "Демо-сессия истекла. Обновите токен в настройках."
        case .notFound: "Диалог или черновик недоступен. Проверьте сессию и ID."
        case .decoding: "Сервер вернул ответ, который не удалось прочитать."
        case .network: "Связь прервалась. Проверьте подключение и повторите."
        case .offline: "Нет сети. Проверьте подключение."
        case .timeout, .server(500...599, _): "Сервер не ответил."
        case let .server(409, text): text ?? "Этот clientMessageId уже использован с другими параметрами."
        case let .server(_, text): text ?? "Сервер не смог обработать запрос."
        }
    }
}

struct APIClient: Sendable {
    let settings: DemoSettings

    struct Reply {
        let bytes: Data
        let simulation: Bool
        func decode<T: Decodable>(_ type: T.Type) throws -> T {
            do { return try JSONDecoder().decode(type, from: bytes) } catch { throw APIError.decoding }
        }
    }
    struct NewConversation: Decodable { let conversationId: String }
    struct DraftRef: Encodable { let draftId: String; let version: Int }
    struct Outgoing: Encodable {
        let clientMessageId: UUID
        let text: String
        var inputMode = "text"
        var draftRef: DraftRef?
        let channel = "IOS"
    }
    struct Decision: Encodable {
        let actionId: UUID
        let version: Int
        let decision: String
        let channel = "IOS"
        var challengeId: UUID? = nil
        var code: String? = nil
    }
    struct SmsRequest: Encodable { let version: Int }
    struct SmsChallenge: Decodable {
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
        var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 15)
        request.httpMethod = body == nil ? "GET" : "POST"
        request.httpBody = body
        request.setValue("Bearer " + settings.token, forHTTPHeaderField: "Authorization")
        request.setValue(UUID().uuidString, forHTTPHeaderField: "X-Request-ID")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        let bytes: Data
        let response: URLResponse
        do { (bytes, response) = try await URLSession.shared.data(for: request) }
        catch let error as URLError where error.code == .timedOut { throw APIError.timeout }
        catch let error as URLError where error.code == .notConnectedToInternet { throw APIError.offline }
        catch { throw APIError.network }
        guard let http = response as? HTTPURLResponse else { throw APIError.network }
        switch http.statusCode {
        case 200...299: return Reply(bytes: bytes, simulation: http.value(forHTTPHeaderField: "X-BUBI-Simulation") == "fixtures")
        case 401: throw APIError.unauthorized
        case 403, 404: throw APIError.notFound
        default:
            struct ErrorText: Decodable { let text: String }
            let message = try? JSONDecoder().decode(ErrorText.self, from: bytes)
            throw APIError.server(http.statusCode, message?.text)
        }
    }
}
