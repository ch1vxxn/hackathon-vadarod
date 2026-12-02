import Foundation
import SwiftData

@Model
final class HistoryCache {
    @Attribute(.unique) var key: String
    var bytes: Data
    init(key: String, bytes: Data) { self.key = key; self.bytes = bytes }
}
