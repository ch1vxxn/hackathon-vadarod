import SwiftUI

struct SettingsView: View {
    let model: ChatViewModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.theme) var theme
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
                        .foregroundStyle(theme.text)
                    SecureField("Токен демо-сессии", text: $fields.token)
                        .accessibilityIdentifier("token")
                        .foregroundStyle(theme.text)
                }
                Section {
                    TextField("conversationId", text: $fields.conversationID)
                        .accessibilityIdentifier("dialog")
                        .foregroundStyle(theme.text)
                } header: { Text("Общий диалог") } footer: {
                    Text("Введите ID с сайта. Пусто — диалог создаст сервер.")
                }
                if let error { Text(error).foregroundStyle(.red) }
                Button("Подключиться") {
                    do { try model.connect(fields); dismiss() }
                    catch { self.error = APIError.settings.notice }
                }.disabled(model.working).tint(theme.accent)
            }
            .scrollContentBackground(.hidden)
            .background(theme.bg)
            .autocorrectionDisabled().textInputAutocapitalization(.never)
            .navigationTitle("Настройки демо")
            .toolbar { Button("Закрыть") { dismiss() }.foregroundStyle(theme.accent) }
        }
    }
}