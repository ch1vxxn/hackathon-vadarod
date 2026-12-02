import SwiftUI

struct SettingsView: View {
    let model: ChatViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.theme) private var theme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @FocusState private var focus: Field?
    @AppStorage("bubi.appearance") private var appearance = "system"
    @State private var fields: DemoSettings
    @State private var error: String?
    @State private var connecting = false

    private enum Field { case address, token }

    init(model: ChatViewModel) {
        self.model = model
        _fields = State(initialValue: model.settings)
    }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 24) {
                    Picker("Оформление", selection: $appearance) {
                        Text("Как в системе").tag("system")
                        Text("Светлое").tag("light")
                        Text("Тёмное").tag("dark")
                    }
                    .padding(12)
                    .background(theme.surface, in: RoundedRectangle(cornerRadius: 16))
                    VStack(alignment: .leading, spacing: 14) {
                        VStack(alignment: .leading, spacing: 6) {
                            Text("Адрес демо-сервера").font(.subheadline.weight(.semibold))
                            TextField("https://сервер/bubi/v1", text: $fields.address)
                                .keyboardType(.URL)
                                .focused($focus, equals: .address)
                                .accessibilityLabel("Адрес демо-сервера")
                                .accessibilityIdentifier("server")
                            Text("Если B9 запущен на другом компьютере, укажите его адрес Wi-Fi и порт 8000.")
                                .font(.footnote).foregroundStyle(theme.textSecondary)
                        }

                        Divider()

                        VStack(alignment: .leading, spacing: 6) {
                            Text("Токен демо-сессии").font(.subheadline.weight(.semibold))
                            SecureField("", text: $fields.token, prompt: Text("Вставьте токен").foregroundStyle(theme.textSecondary))
                                .focused($focus, equals: .token)
                                .accessibilityLabel("Токен демо-сессии")
                                .accessibilityIdentifier("token")
                            Text("Токен обязателен для подключения.")
                                .font(.footnote).foregroundStyle(theme.textSecondary)
                        }
                    }
                    .padding(16)
                    .background(theme.surface, in: RoundedRectangle(cornerRadius: 22))

                    VStack(alignment: .leading, spacing: 6) {
                        Text("Общий диалог").font(.subheadline.weight(.semibold))
                        TextField("conversationId", text: $fields.conversationID)
                            .accessibilityIdentifier("dialog")
                        Text("Введите ID с сайта или оставьте поле пустым для нового диалога.")
                            .font(.footnote).foregroundStyle(theme.textSecondary)
                    }
                    .padding(16)
                    .background(theme.surface, in: RoundedRectangle(cornerRadius: 22))

                    if let error {
                        Label(error, systemImage: "exclamationmark.circle")
                            .font(.subheadline)
                            .foregroundStyle(theme.error)
                            .accessibilityIdentifier("connectionError")
                            .transition(.opacity)
                    }

                    Button(action: connect) {
                        HStack(spacing: 8) {
                            if connecting { ProgressView().tint(theme.textInverse) }
                            Text(connecting ? "Подключаемся…" : "Подключиться")
                        }
                    }
                    .buttonStyle(PrimaryButton())
                    .disabled(connecting)
                    .accessibilityIdentifier("connectDemo")
                }
                .padding(20)
                .foregroundStyle(theme.text)
                .tint(theme.accent)
            }
            .scrollIndicators(.hidden)
            .background(theme.bg.ignoresSafeArea())
            .scrollDismissesKeyboard(.interactively)
            .autocorrectionDisabled().textInputAutocapitalization(.never)
            .animation(reduceMotion ? nil : .easeInOut(duration: 0.2), value: error)
            .navigationTitle("Настройки демо")
            .toolbar { Button("Закрыть") { dismiss() }.disabled(connecting).foregroundStyle(theme.accent) }
        }
        .interactiveDismissDisabled(connecting)
    }

    private func connect() {
        guard !connecting else { return }
        let candidate = DemoSettings(
            address: fields.address.trimmingCharacters(in: .whitespacesAndNewlines),
            conversationID: fields.conversationID.trimmingCharacters(in: .whitespacesAndNewlines),
            token: fields.token.trimmingCharacters(in: .whitespacesAndNewlines)
        )

        guard candidate.url != nil else {
            error = "Введите полный адрес демо-сервера, включая http:// или https://."
            focus = .address
            return
        }
        #if !targetEnvironment(simulator)
        if let host = candidate.url?.host?.lowercased(),
           ["localhost", "::1", "[::1]"].contains(host) || host.hasPrefix("127.") {
            error = "Этот адрес ведёт на сам iPhone. Укажите адрес компьютера с B9."
            focus = .address
            return
        }
        #endif
        guard !candidate.token.isEmpty else {
            error = "Вставьте токен демо-сессии."
            focus = .token
            return
        }
        focus = nil
        error = nil
        connecting = true
        Task {
            defer { connecting = false }
            do {
                try await model.connect(candidate) { fields.conversationID = $0 }
                dismiss()
            } catch let failure as APIError {
                self.error = failure.notice
            } catch {
                self.error = "Не удалось подключиться к демо-серверу."
            }
        }
    }
}
