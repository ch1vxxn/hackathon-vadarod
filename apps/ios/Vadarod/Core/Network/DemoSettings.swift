import Foundation
import Security
import CryptoKit

struct DemoSettings: Equatable, Sendable {
    var address, conversationID, token: String

    static let allowsConnectionEditing: Bool = {
        #if DEBUG
        let environment = ProcessInfo.processInfo.environment
        if environment["BUBI_EDIT_CONNECTION"] == "1" { return true }
        #if targetEnvironment(simulator)
        return environment["BUBI_FIXTURE_TOKEN"] != nil
        #else
        return false
        #endif
        #else
        return false
        #endif
    }()

    var hasConnection: Bool { url != nil && !token.isEmpty }

    static func load() -> Self {
        #if DEBUG && targetEnvironment(simulator)
        let env = ProcessInfo.processInfo.environment
        if let address = env["BUBI_FIXTURE_URL"], let token = env["BUBI_FIXTURE_TOKEN"] {
            let session = Self(address: address, conversationID: env["BUBI_FIXTURE_DIALOG"] ?? "", token: token)
            try? session.save()
            return session
        }
        #endif
        let defaults = UserDefaults.standard
        let address = defaults.string(forKey: "server") ?? Bundle.main.object(forInfoDictionaryKey: "BubiBaseURL") as? String ?? ""
        let id = defaults.string(forKey: "dialog") ?? Bundle.main.object(forInfoDictionaryKey: "BubiConversationID") as? String ?? ""
        var result: CFTypeRef?
        var query = keychainQuery
        query[kSecReturnData as String] = true
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        let token = status == errSecSuccess ? (result as? Data).flatMap { String(data: $0, encoding: .utf8) } : nil
        return Self(address: address, conversationID: id, token: token ?? "")
    }

    private static var keychainQuery: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "com.vadarod.bubi.demo",
         kSecAttrAccount as String: "session"]
    }

    func save() throws {
        let query = Self.keychainQuery
        let values: [String: Any] = [kSecValueData as String: Data(token.utf8),
                                      kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly]
        let status = SecItemUpdate(query as CFDictionary, values as CFDictionary)
        if status == errSecItemNotFound {
            guard SecItemAdd(query.merging(values) { _, value in value } as CFDictionary, nil) == errSecSuccess else {
                throw APIError.settings
            }
        } else if status != errSecSuccess { throw APIError.settings }
        saveSelection()
    }

    func saveSelection() {
        UserDefaults.standard.set(address, forKey: "server")
        UserDefaults.standard.set(conversationID, forKey: "dialog")
    }

    var cacheKey: String {
        SHA256.hash(data: Data([address, conversationID, token].joined(separator: "\u{0}").utf8)).map { String(format: "%02x", $0) }.joined()
    }

    var url: URL? {
        guard var c = URLComponents(string: address), ["http", "https"].contains(c.scheme),
              c.host?.isEmpty == false, c.user == nil, c.password == nil, c.query == nil, c.fragment == nil else { return nil }
        if c.path.isEmpty || c.path == "/" { c.path = "/bubi/v1" }
        return c.url
    }
}
