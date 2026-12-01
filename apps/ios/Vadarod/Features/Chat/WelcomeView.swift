import SwiftUI

struct WelcomeView: View {
    var width: CGFloat
    let select: (String) -> Void

    private let prompts = [
        ("list.bullet.rectangle", "Оплатить счёт"),
        ("building.columns", "Уплатить налоги"),
        ("person.2", "Выплатить зарплату"),
        ("arrow.left.arrow.right", "Перевести себе")
    ]

    var body: some View {
        VStack(spacing: 20) {
            OrbView(diameter: min(width * 0.56, width >= 700 ? 260 : 200))
                .frame(maxWidth: .infinity)

            Text("Чем помочь\nвашему бизнесу?")
                .font(.system(size: 26, weight: .bold, design: .rounded))
                .multilineTextAlignment(.center)
                .foregroundStyle(Theme.text)

            LazyVGrid(
                columns: [GridItem(.flexible(), spacing: 12), GridItem(.flexible(), spacing: 12)],
                spacing: 12
            ) {
                ForEach(prompts, id: \.1) { icon, title in
                    Button { select(title) } label: { card(icon: icon, title: title) }
                        .buttonStyle(.plain)
                }
            }
        }
        .padding(.vertical, 8)
    }

    private func card(icon: String, title: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Image(systemName: icon)
                .font(.system(size: 16, weight: .medium))
                .foregroundStyle(Theme.green)
                .frame(width: 32, height: 32)
                .background(Circle().fill(Theme.greenSoft))
            Spacer(minLength: 2)
            Text(title)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(12)
        .frame(maxWidth: .infinity, minHeight: 88, alignment: .leading)
        .glass()
    }
}

struct HomeView: View {
    let model: ChatViewModel
    let openChat: () -> Void
    let newChat: () -> Void
    let openSession: (String) -> Void
    let openSettings: () -> Void
    @Environment(\.dynamicTypeSize) private var type

    private let actions = [
        ("list.bullet.rectangle", "Оплатить счёт"),
        ("building.columns", "Уплатить налоги"),
        ("person.2", "Выплатить зарплату"),
        ("arrow.left.arrow.right", "Перевести себе")
    ]

    var body: some View {
        VStack(spacing: 0) {
            header
            ScrollView {
                VStack(spacing: 20) {
                    hero
                    quickActions
                    if !model.sessions.isEmpty {
                        history.padding(.bottom, 8)
                    }
                }
                .padding(.horizontal, 20)
                .padding(.vertical, 6)
            }
            composer
        }
        .background(Theme.glassGradient.ignoresSafeArea())
        .toolbar(.hidden, for: .navigationBar)
    }

    private var hero: some View {
        VStack(spacing: 12) {
            HStack(spacing: 6) {
                Circle().fill(Theme.green).frame(width: 6, height: 6)
                Text("BUBI ASSISTANT")
                    .font(.system(size: 10, weight: .semibold))
                    .tracking(1.5)
                    .foregroundStyle(Theme.green)
            }

            Button(action: newChat) {
                OrbView(diameter: 160, usesHeroStyle: true)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Новый чат")
            .accessibilityIdentifier("newChat")

            VStack(spacing: 2) {
                Text("Чем помочь")
                    .foregroundStyle(Theme.text)
                Text("вашему бизнесу?")
                    .foregroundStyle(Theme.green)
            }
            .font(.system(size: 28, weight: .bold, design: .rounded))
            .multilineTextAlignment(.center)
            .lineLimit(1)
            .minimumScaleFactor(0.75)

            Text("Платежи, документы и финансы")
                .font(.system(size: 13))
                .foregroundStyle(Theme.textMuted)
                .multilineTextAlignment(.center)
        }
        .padding(24)
        .frame(maxWidth: .infinity)
        .glass()
    }

    private var quickActions: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Быстрые действия")
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(Theme.text)

            LazyVGrid(
                columns: Array(repeating: GridItem(.flexible(), spacing: 12), count: type.isAccessibilitySize ? 1 : 2),
                spacing: 12
            ) {
                ForEach(actions, id: \.1) { icon, title in
                    Button {
                        model.input = title
                        openChat()
                    } label: {
                        quickActionCard(icon: icon, title: title)
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }

    private func quickActionCard(icon: String, title: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top) {
                Image(systemName: icon)
                    .font(.system(size: 18, weight: .medium))
                    .foregroundStyle(Theme.green)
                    .frame(width: 36, height: 36)
                    .background(Circle().fill(Theme.greenSoft))
                Spacer()
                Image(systemName: "arrow.up.right")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(Theme.green.opacity(0.6))
            }
            Spacer(minLength: 4)
            Text(title)
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(Theme.text)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(14)
        .frame(maxWidth: .infinity, minHeight: 92, alignment: .leading)
        .glass()
    }

    private var header: some View {
        HStack {
            Button(action: openSettings) {
                Image(systemName: "line.3.horizontal")
                    .font(.system(size: 18, weight: .semibold))
                    .foregroundStyle(Theme.green)
                    .frame(width: 42, height: 42)
                    .glass()
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Настройки")
            .accessibilityIdentifier("settings")

            Spacer()
            VStack(spacing: 2) {
                Text("BUBI")
                    .font(.system(size: 24, weight: .bold, design: .rounded))
                    .foregroundStyle(Theme.text)
                HStack(spacing: 4) {
                    Text("Vadarod").font(.system(size: 12, weight: .medium))
                    Circle().fill(Theme.green).frame(width: 5, height: 5)
                }
                .foregroundStyle(Theme.green)
            }
            Spacer()
            Color.clear.frame(width: 42, height: 42)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 10)
    }

    private var history: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("История чатов")
                .font(.system(size: 16, weight: .semibold))
                .foregroundStyle(Theme.text)
            VStack(spacing: 0) {
                ForEach(model.sessions.prefix(5)) { session in
                    Button { openSession(session.id) } label: { historyRow(session) }
                        .buttonStyle(.plain)
                }
            }
            .glass()
        }
    }

    private func historyRow(_ session: ChatSession) -> some View {
        HStack(spacing: 12) {
            Image(systemName: "bubble.left.and.bubble.right")
                .foregroundStyle(Theme.green)
            Text(session.title)
                .font(.subheadline)
                .foregroundStyle(Theme.text)
                .lineLimit(1)
            Spacer()
            Text(session.updatedAt.formatted(date: .abbreviated, time: .shortened))
                .font(.caption)
                .foregroundStyle(Theme.textMuted)
            Image(systemName: "chevron.right")
                .font(.caption.weight(.semibold))
                .foregroundStyle(Theme.green)
        }
        .padding(.horizontal, 14)
        .frame(minHeight: 44)
        .contentShape(Rectangle())
    }

    private var composer: some View {
        HStack(spacing: 10) {
            Image(systemName: "paperclip")
                .font(.system(size: 18, weight: .medium))
                .foregroundStyle(Theme.green.opacity(0.8))
            Button(action: openChat) {
                Text("Что нужно сделать?")
                    .lineLimit(1)
                    .foregroundStyle(Theme.textMuted)
                    .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("openComposer")
            Button("Отправить", systemImage: "arrow.up", action: openChat)
                .labelStyle(.iconOnly)
                .font(.headline)
                .frame(width: 44, height: 44)
                .foregroundStyle(.white)
                .background(Circle().fill(Theme.green))
        }
        .padding(.leading, 16)
        .padding(.trailing, 8)
        .frame(height: 58)
        .glass()
        .padding(.horizontal, 20)
        .padding(.vertical, 8)
    }
}