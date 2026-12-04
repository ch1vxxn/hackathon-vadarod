import XCTest

// Run b2_failure_server.py and pass TEST_RUNNER_B2_FAULT_URL to xcodebuild.
@MainActor
final class B2FailureTests: XCTestCase {
    private func launch(_ scenario: String) throws -> XCUIApplication {
        guard let address = ProcessInfo.processInfo.environment["B2_FAULT_URL"] else {
            throw XCTSkip("Укажите URL локального b2_failure_server.py в TEST_RUNNER_B2_FAULT_URL.")
        }
        let app = XCUIApplication()
        app.launchEnvironment["BUBI_FIXTURE_URL"] = address
        app.launchEnvironment["BUBI_FIXTURE_TOKEN"] = scenario + "-" + UUID().uuidString
        app.launchEnvironment["BUBI_FIXTURE_DIALOG"] = scenario + "-" + UUID().uuidString
        app.launch()
        return app
    }

    private func capture(_ name: String, in app: XCUIApplication) {
        let image = XCTAttachment(screenshot: app.screenshot())
        image.name = name
        image.lifetime = .keepAlways
        add(image)
    }

    func testUnauthorized() throws {
        let app = try launch("unauthorized")
        XCTAssertTrue(app.staticTexts["Демо-сессия истекла. Обновите токен в настройках."].waitForExistence(timeout: 8))
        XCTAssertTrue(app.buttons["Настройки"].isHittable)
        capture("SE-fault-401", in: app)
        app.buttons["Настройки"].tap()
        XCTAssertTrue(app.secureTextFields["token"].exists)
    }

    func testReturningHomeStartsFreshConversationOnReentry() throws {
        let app = try launch("previous")
        let home = app.staticTexts["Чем помочь вашему бизнесу?"]
        XCTAssertTrue(home.waitForExistence(timeout: 5))
        let composer = app.descendants(matching: .any)["composer"].firstMatch
        composer.tap()
        let previous = app.staticTexts["Предыдущий диалог"]
        XCTAssertTrue(previous.waitForExistence(timeout: 5))

        let plus = app.buttons["chatHome"]
        XCTAssertTrue(plus.waitForExistence(timeout: 5))
        plus.tap()
        XCTAssertTrue(home.waitForExistence(timeout: 5))
        XCTAssertFalse(plus.exists)
        composer.tap()
        XCTAssertTrue(plus.waitForExistence(timeout: 5))
        XCTAssertFalse(previous.exists)
        XCTAssertFalse(app.staticTexts["Новый диалог"].exists)
        app.buttons["chatHistory"].tap()
        app.buttons["workspaceSettings"].tap()
        let dialog = app.textFields["dialog"]
        XCTAssertTrue(dialog.waitForExistence(timeout: 5))
        XCTAssertTrue((dialog.value as? String)?.hasPrefix("created-") == true)
        app.buttons["Закрыть"].tap()
        app.buttons["chatHistory"].tap()
        let oldSession = app.buttons.containing(.staticText, identifier: "Предыдущий диалог").firstMatch
        XCTAssertTrue(oldSession.waitForExistence(timeout: 5))
        oldSession.tap()
        XCTAssertTrue(previous.waitForExistence(timeout: 5))
    }

    private func send(_ text: String, in app: XCUIApplication) throws -> XCUIElement {
        let input = app.textViews["composer"].exists ? app.textViews["composer"] : app.textFields["composer"]
        input.tap()
        input.typeText(text)
        let send = app.buttons["Отправить"]
        XCTAssertTrue(send.isEnabled)
        send.tap()
        return input
    }

    func testConflictRefreshesHistory() throws {
        let app = try launch("conflict")
        _ = try send("Проверка конфликта", in: app)
        XCTAssertTrue(app.staticTexts["Этот clientMessageId уже использован с другими параметрами."].waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts["История обновлена после конфликта"].exists)
        XCTAssertFalse(app.buttons["Повторить"].exists)
        capture("SE-fault-409", in: app)
    }

    func testSlowHistoryRefreshAllowsAnotherMessage() throws {
        let app = try launch("slowSync")
        _ = try send("First message", in: app)
        XCTAssertTrue(app.staticTexts["Готово: First message"].waitForExistence(timeout: 5))
        _ = try send("Second message", in: app)
        XCTAssertTrue(app.staticTexts["Готово: Second message"].waitForExistence(timeout: 5))
    }

    private func retry(_ scenario: String, text: String, error: String, errorTimeout: TimeInterval = 25) throws {
        let app = try launch(scenario)
        let input = try send(text, in: app)
        XCTAssertTrue(app.staticTexts[error].waitForExistence(timeout: errorTimeout))
        XCTAssertEqual(input.value as? String, text)
        XCTAssertFalse(app.buttons["Отправить"].isEnabled)
        let retry = app.buttons["Повторить"]
        XCTAssertTrue(retry.isHittable)
        capture("SE-fault-" + scenario, in: app)
        retry.tap()
        XCTAssertTrue(app.staticTexts["Ответ после повтора"].waitForExistence(timeout: 8))
        XCTAssertTrue(app.staticTexts[text].exists)
        if scenario == "unavailable" { capture("SE-fault-retry-success", in: app) }
    }

    func testServiceUnavailable() throws {
        try retry("unavailable", text: "Повтор сообщения", error: "Сервер временно недоступен.")
    }

    func testTimeout() throws {
        try retry("timeout", text: "Проверка таймаута", error: "Сервер не ответил вовремя.", errorTimeout: 60)
    }

    func testDisconnectedTransport() throws {
        try retry("disconnect", text: "Текст сохранён", error: "Связь прервалась. Проверьте подключение и повторите.")
    }
}
