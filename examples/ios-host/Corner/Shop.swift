import Foundation
import Security

/// Somebody who has signed in, as the shop's service has answered.
struct Account: Codable, Equatable {
    /// It never changes, and never belongs to somebody else later.
    let id: String
    let name: String
    let email: String

    /// The login. It goes to the shop's service and nowhere else.
    let token: String
}

/// The app's own client of the shop's service. It shares nothing with what the Moonpool libraries use for a mini app, and it asks an
/// origin that the mini app cannot ask.
@MainActor
final class Shop {
    private static let service = "https://localhost:47443"

    /// Nil while nobody has signed in.
    private(set) var account = Login.read()

    private var signingIn = false

    /// The service does not accept the login any more.
    private let onLoginEnded: () -> Void

    private let session: URLSession = {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 5
        return URLSession(configuration: configuration)
    }()

    init(onLoginEnded: @escaping () -> Void) { self.onLoginEnded = onLoginEnded }

    /// Whether it has worked. Nil if somebody is signing in already.
    func signIn(_ user: String) async -> Bool? {
        guard account == nil, !signingIn else { return nil }
        signingIn = true
        defer { signingIn = false }
        var request = URLRequest(url: URL(string: Self.service + "/login")!)
        request.httpMethod = "POST"
        request.httpBody = Data(user.utf8)
        // Nobody has an empty id.
        guard let found = await ask(request, for: Account.self).found, !found.id.isEmpty else { return false }
        Login.write(found)
        account = found
        return true
    }

    func signOut() {
        account = nil
        Login.delete()
    }

    /// The points of whoever has signed in. Nil if the service does not say, or if somebody else is there meanwhile.
    func points() async -> Int? {
        guard let asking = account else { return nil }
        var request = URLRequest(url: URL(string: Self.service + "/me")!)
        request.setValue("Bearer \(asking.token)", forHTTPHeaderField: "Authorization")
        let (status, found) = await ask(request, for: Points.self)
        guard asking == account else { return nil }
        if status == 401 { onLoginEnded() }
        return found?.points
    }

    /// The status, which is 0 without an answer, and what a good one says.
    private func ask<Answer: Decodable>(_ request: URLRequest, for _: Answer.Type) async -> (status: Int, found: Answer?) {
        guard let (data, response) = try? await session.data(for: request), let status = (response as? HTTPURLResponse)?.statusCode else {
            return (0, nil)
        }
        return (status, status == 200 ? try? JSONDecoder().decode(Answer.self, from: data) : nil)
    }

    private struct Points: Decodable {
        let points: Int
    }
}

/// The login in the keychain. It works on this device only, also if somebody has a backup of it.
private enum Login {
    private static var place: [CFString: Any] { [kSecClass: kSecClassGenericPassword, kSecAttrService: "login", kSecAttrAccount: "account"] }

    static func read() -> Account? {
        var found: CFTypeRef?
        guard SecItemCopyMatching(place.merging([kSecReturnData: true]) { $1 } as CFDictionary, &found) == errSecSuccess else { return nil }
        return (found as? Data).flatMap { try? JSONDecoder().decode(Account.self, from: $0) }
    }

    static func write(_ account: Account) {
        delete()
        let item: [CFString: Any] = [
            kSecValueData: try! JSONEncoder().encode(account), kSecAttrAccessible: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        let status = SecItemAdd(place.merging(item) { $1 } as CFDictionary, nil)
        assert(status == errSecSuccess, "the login cannot be kept: \(status)")
    }

    static func delete() {
        SecItemDelete(place as CFDictionary)
    }
}
