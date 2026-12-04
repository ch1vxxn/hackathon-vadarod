import XCTest

final class CheckpointTests: XCTestCase {
    @MainActor
    func testSwipeRightOpensWorkspaceAndLeftClosesIt() {
        let app = XCUIApplication()
        app.launch()
        XCTAssertTrue(app.buttons["chatHistory"].waitForExistence(timeout: 5))
        let left = app.coordinate(withNormalizedOffset: CGVector(dx: 0.20, dy: 0.40))
        let right = app.coordinate(withNormalizedOffset: CGVector(dx: 0.72, dy: 0.40))
        let opened = app.buttons["workspaceChats"]
        right.press(forDuration: 0.05, thenDragTo: left)
        XCTAssertFalse(opened.exists)
        left.press(forDuration: 0.05, thenDragTo: right)
        XCTAssertTrue(opened.waitForExistence(timeout: 5))
        app.swipeUp()
        XCTAssertTrue(opened.exists)
        right.press(forDuration: 0.05, thenDragTo: left)
        XCTAssertTrue(app.buttons["chatHistory"].waitForExistence(timeout: 5))
        XCTAssertFalse(opened.exists)
    }

    @MainActor
    func testMainComposerAndWorkspaceNavigation() {
        let app = XCUIApplication()
        app.launch()
        let composer = app.descendants(matching: .any)["composer"].firstMatch
        XCTAssertTrue(composer.waitForExistence(timeout: 5))
        composer.tap()
        let keyboard = app.keyboards.firstMatch
        XCTAssertTrue(keyboard.waitForExistence(timeout: 5))
        XCTAssertLessThanOrEqual(composer.frame.maxY, keyboard.frame.minY)
        let history = app.buttons["chatHistory"]
        XCTAssertTrue(history.isHittable)
        history.tap()
        let chats = app.buttons["workspaceChats"]
        XCTAssertTrue(chats.waitForExistence(timeout: 5))
        let home = app.buttons["workspaceHome"]
        XCTAssertTrue(home.waitForExistence(timeout: 5))
        app.buttons["workspaceDocuments"].tap()
        XCTAssertTrue(app.navigationBars["Документы"].waitForExistence(timeout: 5))
        XCTAssertFalse(keyboard.exists)
        app.navigationBars["Документы"].buttons.firstMatch.tap()
        history.tap()
        app.buttons["workspaceHome"].tap()
        XCTAssertTrue(composer.waitForExistence(timeout: 5))
    }

    @MainActor
    func testHistoryAndProfileNavigation() throws {
        let app = XCUIApplication()
        app.launch()

        let history = app.buttons["chatHistory"]
        XCTAssertTrue(history.waitForExistence(timeout: 5))
        history.tap()
        XCTAssertTrue(app.buttons["workspaceChats"].waitForExistence(timeout: 5))
        capture("Боковое меню", app)

        let profile = app.buttons["profile"]
        XCTAssertTrue(profile.waitForExistence(timeout: 5))
        profile.tap()
        XCTAssertTrue(app.navigationBars["Профиль"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Сеанс BUBI"].exists)
        app.buttons["Закрыть"].tap()
        XCTAssertTrue(history.waitForExistence(timeout: 5))
    }

    @MainActor
    func testPlusReturnsHomeAndClosesKeyboard() throws {
        let fixture = try FixtureSettings()
        let app = XCUIApplication()
        app.launchEnvironment["BUBI_FIXTURE_URL"] = fixture.address
        app.launchEnvironment["BUBI_FIXTURE_TOKEN"] = fixture.token
        app.launchEnvironment["BUBI_FIXTURE_DIALOG"] = fixture.dialog
        app.launch()

        let home = app.staticTexts["Чем помочь вашему бизнесу?"]
        let plus = app.buttons["chatHome"]
        XCTAssertTrue(home.waitForExistence(timeout: 5))
        XCTAssertFalse(plus.exists)
        enterChatFromStart(app)
        XCTAssertTrue(plus.waitForExistence(timeout: 5))
        plus.tap()
        XCTAssertTrue(home.waitForExistence(timeout: 5))
        XCTAssertFalse(plus.exists)

        let composer = app.descendants(matching: .any)["composer"].firstMatch
        XCTAssertTrue(composer.waitForExistence(timeout: 5))
        XCTAssertFalse(app.keyboards.firstMatch.waitForExistence(timeout: 2))

        composer.tap()
        composer.typeText("Test BUBI")
        XCTAssertEqual(composer.value as? String, "Test BUBI")
    }

    @MainActor
    func testFixtureChatAndDraft() async throws {
        let fixture = try FixtureSettings()
        let app = XCUIApplication()
        app.launchEnvironment["BUBI_FIXTURE_URL"] = fixture.address
        app.launchEnvironment["BUBI_FIXTURE_TOKEN"] = fixture.token
        app.launchEnvironment["BUBI_FIXTURE_DIALOG"] = fixture.dialog
        app.launch()
        let simulation = app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", "Симуляция")).firstMatch
        XCTAssertTrue(simulation.waitForExistence(timeout: 8))
        let composer = app.textViews["composer"].exists ? app.textViews["composer"] : app.textFields["composer"]
        func send(_ text: String) {
            composer.tap()
            composer.typeText(text)
            app.buttons["Отправить"].tap()
        }
        send("find")
        XCTAssertTrue(element(containing: "2026-11-12", in: app).waitForExistence(timeout: 8))
        let peer = try await Self.webDraft(fixture: fixture)
        XCUIDevice.shared.press(.home)
        app.activate()
        let open = app.buttons["openDraft"]
        XCTAssertTrue(open.waitForExistence(timeout: 8))
        composer.tap()
        composer.typeText("keep")
        open.tap()
        XCTAssertTrue(app.navigationBars["Черновик"].waitForExistence(timeout: 5))
        XCTAssertTrue(element(containing: peer.draftId, in: app).exists)
        XCTAssertTrue(element(containing: peer.amount + " " + peer.currency, in: app).exists)
        XCTAssertTrue(element(containing: "Версия, " + String(peer.version), in: app).exists)
        XCTAssertTrue(element(containing: peer.recipientAccount, in: app).exists)
        XCTAssertTrue(app.buttons["Подтвердить по SMS"].exists)
        XCTAssertTrue(app.buttons["Отмена"].exists)
        let updated = try await Self.webDraft(fixture: fixture)
        XCTAssertEqual(updated.draftId, peer.draftId)
        XCTAssertGreaterThan(updated.version, peer.version)
        app.buttons["Подтвердить по SMS"].tap()
        XCTAssertTrue(app.staticTexts["Изменения черновика"].waitForExistence(timeout: 8))
        XCTAssertTrue(element(containing: "Сумма: " + peer.amount, in: app).exists)
        XCTAssertTrue(element(containing: "Версия, " + String(updated.version), in: app).waitForExistence(timeout: 8))
        XCTAssertTrue(element(containing: updated.amount + " " + updated.currency, in: app).exists)
        let screenshot = XCTAttachment(screenshot: app.screenshot())
        screenshot.name = "Черновик после обновления"
        screenshot.lifetime = .keepAlways
        add(screenshot)
        app.navigationBars.buttons.firstMatch.tap()
        XCTAssertEqual(composer.value as? String, "keep")
        open.tap()
        app.buttons["Подтвердить по SMS"].tap()
        XCTAssertTrue(app.staticTexts["Черновик закрыт"].waitForExistence(timeout: 8))
        let statuses = try await Self.fixtureStatuses(fixture: fixture)
        XCTAssertEqual(statuses.filter { $0.draftId == updated.draftId }.count, 1)
        XCTAssertNotNil(statuses.first { $0.draftId == updated.draftId }?.documentId)
    }

    private struct LiveSettings {
        let address: String
        let token: String
        let dialog: String

        init() throws {
            let env = ProcessInfo.processInfo.environment
            guard let address = env["B2_URL"], let token = env["B2_TOKEN"], let dialog = env["B2_DIALOG"] else {
                throw XCTSkip("Для проверки живого B2 передайте адрес, токен и ID диалога в окружении тестового раннера.")
            }
            self.address = address
            self.token = token
            self.dialog = dialog
        }
    }

    @MainActor
    func testConnectUsingLiveSettings() throws {
        let settings = try LiveSettings()
        let app = launchLive(settings)
        app.buttons["chatHistory"].tap()
        app.buttons["settings"].tap()
        XCTAssertEqual(app.textFields["server"].value as? String, settings.address)
        XCTAssertEqual(app.textFields["dialog"].value as? String, settings.dialog)
        app.buttons["Закрыть"].tap()
        XCTAssertTrue(element(containing: "Уточните", in: app).waitForExistence(timeout: 12))
        XCTAssertFalse(app.buttons["openDraft"].exists)
    }

    @MainActor
    private func launchLive(_ settings: LiveSettings) -> XCUIApplication {
        let app = XCUIApplication()
        app.launchEnvironment["BUBI_FIXTURE_URL"] = settings.address
        app.launchEnvironment["BUBI_FIXTURE_TOKEN"] = settings.token
        app.launchEnvironment["BUBI_FIXTURE_DIALOG"] = settings.dialog
        app.launch()
        return app
    }

    @MainActor
    func testLiveSharedHistory() async throws {
        let settings = try LiveSettings()
        let app = launchLive(settings)
        enterChatFromStart(app)
        XCTAssertFalse(element(containing: "Симуляция", in: app).exists)
        let messages = try await Self.history(settings)
        let webText = ProcessInfo.processInfo.environment["B2_WEB_TEXT"] ?? "Тест с Web"
        let webIndex = try XCTUnwrap(messages.lastIndex { $0.role == "user" && $0.text == webText })
        let webReply = try XCTUnwrap(messages.dropFirst(webIndex + 1).first)
        let webResponse = element(containing: webReply.text, in: app)
        reveal(webResponse, in: app)
        XCTAssertTrue(webResponse.waitForExistence(timeout: 8))
        capture("01-web-history", app)
        let composer = app.textViews["composer"].exists ? app.textViews["composer"] : app.textFields["composer"]
        composer.tap()
        composer.typeText("Тест с iPhone")
        app.buttons["Отправить"].tap()
        let ownText = element(containing: "Тест с iPhone", in: app)
        XCTAssertTrue(ownText.waitForExistence(timeout: 8))
        let updated = try await Self.history(settings)
        let sent = try XCTUnwrap(updated.lastIndex { $0.role == "user" && $0.text == "Тест с iPhone" })
        let reply = try XCTUnwrap(updated.dropFirst(sent + 1).first)
        let response = element(containing: reply.text, in: app)
        XCTAssertTrue(response.waitForExistence(timeout: 8))
        capture("02-ios-response", app)
        app.terminate()
        app.launch()
        enterChatFromStart(app)
        XCTAssertTrue(response.waitForExistence(timeout: 10))
        XCTAssertTrue(ownText.waitForExistence(timeout: 10))
        XCTAssertFalse(app.buttons["openDraft"].exists)
        XCTAssertFalse(app.buttons["Подтвердить по SMS"].exists)
    }

    @MainActor
    func testLiveB9MixedForecastAndTraces() throws {
        let app = launchLive(try LiveSettings())
        enterChatFromStart(app)
        let why = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "trace-")).firstMatch
        XCTAssertTrue(why.waitForExistence(timeout: 12))
        reveal(why, in: app)
        why.tap()
        XCTAssertTrue(app.navigationBars["Почему?"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.staticTexts["Что произошло"].waitForExistence(timeout: 8))
        app.buttons["Готово"].tap()
        let headline = element(containing: "Прогноз до", in: app)
        reveal(headline, in: app)
        XCTAssertTrue(headline.exists)
    }

    @MainActor
    func testLegalExplanationShowsSourcesAndCollapsesRequestID() throws {
        let app = launchLive(try LiveSettings())
        enterChatFromStart(app)
        let why = app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "trace-")).firstMatch
        XCTAssertTrue(why.waitForExistence(timeout: 12))
        reveal(why, in: app)
        why.tap()
        XCTAssertTrue(app.navigationBars["Почему?"].waitForExistence(timeout: 5))
        XCTAssertTrue(element(containing: "Подать декларацию нужно не позднее 20.01.2027", in: app).exists)
        XCTAssertTrue(element(containing: "Уплатить налог нужно не позднее 22.01.2027", in: app).exists)
        XCTAssertTrue(element(containing: "ст. 217", in: app).exists)
        XCTAssertFalse(element(containing: "nk-217-p3-2026", in: app).exists)
        XCTAssertFalse(app.staticTexts["Идентификатор запроса"].exists)
        capture("Правовые основания", app)
        app.swipeUp()
        let support = app.buttons["Для поддержки"]
        reveal(support, in: app)
        support.tap()
        XCTAssertTrue(app.staticTexts["Идентификатор запроса"].exists)
    }

    private struct HistoryMessage: Decodable {
        let role, text: String
    }

    private static func history(_ settings: LiveSettings) async throws -> [HistoryMessage] {
        struct History: Decodable { let messages: [HistoryMessage] }
        let base = try XCTUnwrap(URL(string: settings.address))
        var request = URLRequest(url: base.appending(path: "conversations").appending(path: settings.dialog))
        request.setValue("Bearer " + settings.token, forHTTPHeaderField: "Authorization")
        let (data, response) = try await URLSession.shared.data(for: request)
        XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
        return try JSONDecoder().decode(History.self, from: data).messages
    }

    @MainActor
    private func enterChatFromStart(_ app: XCUIApplication) {
        if app.staticTexts["Чем помочь вашему бизнесу?"].exists {
            app.descendants(matching: .any)["composer"].firstMatch.tap()
        }
    }

    @MainActor
    private func reveal(_ button: XCUIElement, in app: XCUIApplication) {
        let scroll = app.scrollViews.firstMatch
        for _ in 0..<12 where !button.isHittable { scroll.swipeUp() }
    }

    @MainActor
    private func capture(_ name: String, _ app: XCUIApplication) {
        let image = XCTAttachment(screenshot: app.screenshot())
        image.name = name
        image.lifetime = .keepAlways
        add(image)
    }

    @MainActor
    private func element(containing text: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", text)).firstMatch
    }

    private struct PeerDraft: Decodable {
        let draftId, amount, currency, recipientAccount: String
        let version: Int
    }

    private struct FixtureStatus: Decodable {
        let draftId: String?
        let documentId: Int?
    }

    private struct FixtureSettings {
        let address: String
        let token: String
        let dialog: String

        init() throws {
            let env = ProcessInfo.processInfo.environment
            guard let token = env["BUBI_FIXTURE_TOKEN"] else {
                throw XCTSkip("Передайте TEST_RUNNER_BUBI_FIXTURE_TOKEN для проверки второго клиента.")
            }
            self.address = env["BUBI_FIXTURE_URL"] ?? "http://127.0.0.1:8765/bubi/v1"
            self.token = token
            self.dialog = env["BUBI_FIXTURE_DIALOG"] ?? "fixture-dialog"
        }

        func conversationURL() throws -> URL {
            try XCTUnwrap(URL(string: address)).appending(path: "conversations").appending(path: dialog)
        }
    }

    private static func fixtureStatuses(fixture: FixtureSettings) async throws -> [FixtureStatus] {
        struct Row: Decodable { let kind: String; let data: FixtureStatus? }
        struct History: Decodable { let messages: [Row] }
        let url = try fixture.conversationURL()
        var request = URLRequest(url: url)
        request.setValue("Bearer " + fixture.token, forHTTPHeaderField: "Authorization")
        let (data, response) = try await URLSession.shared.data(for: request)
        XCTAssertEqual((response as? HTTPURLResponse)?.statusCode, 200)
        return try JSONDecoder().decode(History.self, from: data).messages
            .filter { $0.kind == "payment_status" }.compactMap { $0.data }
    }

    private static func webDraft(fixture: FixtureSettings) async throws -> PeerDraft {
        struct Response: Decodable { let data: PeerDraft }
        let url = try fixture.conversationURL().appending(path: "messages")
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.setValue("Bearer " + fixture.token, forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(UUID().uuidString, forHTTPHeaderField: "X-Request-ID")
        request.httpBody = try JSONEncoder().encode(["text": "Черновик с веба", "channel": "WEB", "clientMessageId": UUID().uuidString])
        let (data, response) = try await URLSession.shared.data(for: request)
        XCTAssertEqual((response as? HTTPURLResponse)?.value(forHTTPHeaderField: "X-BUBI-Simulation"), "fixtures")
        return try JSONDecoder().decode(Response.self, from: data).data
    }
}
