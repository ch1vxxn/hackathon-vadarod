import SwiftUI

struct SettingsView: View {
    let model: ChatViewModel
    @Environment(\.dismiss) private var dismiss
    @State private var fields: DemoSettings
    @State private var error: String?

    init(model: ChatViewModel) {
        self.model = model
        _fields = State(initialValue: model.settings)
    }

    var body: some View {
        NavigationStack {
            Form {
                Section("Демо-сервер") {
                    TextField("Адрес с /bubi/v1", text: $fields.address)
                        .keyboardType(.URL).accessibilityIdentifier("server")
                        .foregroundStyle(Theme.text)
                    SecureField("Токен демо-сессии", text: $fields.token)
                        .accessibilityIdentifier("token")
                        .foregroundStyle(Theme.text)
                }
                Section {
                    TextField("conversationId", text: $fields.conversationID)
                        .accessibilityIdentifier("dialog")
                        .foregroundStyle(Theme.text)
                } header: { Text("Общий диалог") } footer: {
                    Text("Введите ID с сайта. Если оставить поле пустым, приложение запросит диалог у сервера.")
                }
                if let error { Text(error).foregroundStyle(.red) }
                Button("Подключиться") {
                    do { try model.connect(fields); dismiss() }
                    catch { self.error = APIError.settings.notice }
                }.disabled(model.working)
                    .tint(Theme.green)
            }
            .scrollContentBackground(.hidden)
            .background(Theme.glassGradient)
            .autocorrectionDisabled().textInputAutocapitalization(.never)
            .navigationTitle("Настройки демо")
            .toolbar { Button("Закрыть") { dismiss() }.foregroundStyle(Theme.green) }
        }
    }
}