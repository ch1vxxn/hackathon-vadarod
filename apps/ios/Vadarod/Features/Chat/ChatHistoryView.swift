import SwiftUI

struct ChatHistoryView: View {
    let model: ChatViewModel
    let openSession: (String) -> Void
    let openHome: () -> Void
    let openSettings: () -> Void
    let openDocuments: () -> Void
    let openProfile: () -> Void
    let close: () -> Void

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var showsChats = true

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                header
                VStack(alignment: .leading, spacing: 8) {
                    menu("Главная", "house", "workspaceHome", openHome, selected: true)
                    menu("Диалоги", "bubble.left.and.bubble.right", "workspaceChats") {
                        withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.18)) {
                            showsChats.toggle()
                        }
                    }
                    if showsChats { chats }
                    menu("Документы", "doc.on.doc", "workspaceDocuments", openDocuments)
                    menu("Настройки", "gearshape", "workspaceSettings", openSettings)
                }
            }
            .padding(.horizontal, 20).padding(.top, 12)
        }
        .scrollIndicators(.hidden)
        .safeAreaInset(edge: .bottom) {
            menu("Профиль", "person.crop.circle", "profile", openProfile)
                .padding().background(palette.backgroundTop)
        }
        .background { HomeBackground() }
    }

    // MARK: - Header
    private var header: some View {
        HStack(spacing: 10) {
            StartOrbView(diameter: 24, animated: false)
                .frame(width: 42, height: 42)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text("BUBI").font(.headline).foregroundStyle(palette.text)
                Text("Бизнес-ассистент").font(.caption).foregroundStyle(palette.textSecondary)
            }
            Spacer(minLength: 0)
            Button(action: openSettings) {
                EmeraldIcon(symbol: "gearshape")
                    .emeraldSurface(Circle(), material: .ultraThinMaterial)
            }
            .accessibilityLabel("Настройки демо")
            .accessibilityIdentifier("settings")
            Button(action: close) {
                EmeraldIcon(symbol: "xmark")
                    .emeraldSurface(Circle(), material: .ultraThinMaterial)
            }
            .accessibilityLabel("Закрыть историю")
        }
        .buttonStyle(.plain)
        .padding(.bottom, 6)
    }

    // MARK: - Chats
    @ViewBuilder private var chats: some View {
        if model.sessions.isEmpty {
            Text("История пока пуста. Создайте диалог кнопкой «+» в чате.")
                .font(.subheadline)
                .foregroundStyle(palette.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 12).padding(.vertical, 8)
        } else {
            ScrollView {
                LazyVStack(spacing: 10) {
                    ForEach(model.sessions) { session in
                        Button { openSession(session.id) } label: {
                            ChatSessionRow(session: session)
                        }
                        .buttonStyle(PressFeedbackStyle())
                        .disabled(model.working)
                        .accessibilityHint("Открывает сохранённый диалог")
                        .liquidGlass(
                            tint: palette.glassTint,
                            fallback: palette.glassFallback,
                            border: palette.glassBorder
                        )
                    }
                }
                .padding(.vertical, 4)
            }
            .frame(maxHeight: 300)
            .scrollIndicators(.hidden)
        }
    }

    private func menu(_ title: String, _ icon: String, _ id: String,
                      _ action: @escaping () -> Void, selected: Bool = false) -> some View {
        Button(action: action) {
            Label(title, systemImage: icon)
                .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                .foregroundStyle(palette.accent)
                .padding(.horizontal, 12)
                .background(palette.accent.opacity(selected ? 0.14 : 0),
                            in: RoundedRectangle(cornerRadius: 16))
                .emeraldSurface(RoundedRectangle(cornerRadius: 16))
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier(id)
    }
}

struct ChatSessionRow: View {
    let session: ChatSession

    @Environment(\.colorScheme) private var colorScheme

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "bubble.left.and.bubble.right")
                .foregroundStyle(palette.accent)
                .accessibilityHidden(true)

            VStack(alignment: .leading, spacing: 4) {
                Text(session.title)
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(palette.text)
                    .lineLimit(2)
                Text(session.updatedAt.formatted(date: .abbreviated, time: .shortened))
                    .font(.caption)
                    .foregroundStyle(palette.textSecondary)
            }

            Spacer(minLength: 8)

            Image(systemName: "chevron.right")
                .font(.caption.weight(.semibold))
                .foregroundStyle(palette.accent)
                .accessibilityHidden(true)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
        .frame(minHeight: 56)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
    }
}
