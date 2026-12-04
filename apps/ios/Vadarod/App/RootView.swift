import SwiftUI
import SwiftData

enum Route: Hashable { case draft(String), documents }

struct RootView: View {
    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var phase
    @Environment(\.modelContext) private var context
    @State private var model = ChatViewModel()
    @State private var path: [Route] = []
    @State private var settingsOpen = false
    @State private var profileOpen = false
    @AppStorage("bubi.appearance") private var appearance = "system"
    @State private var showsSplash = true
    @State private var splashStartedAt: Date?
    private static let orbitSeconds = 0.62
    @State private var showsHistory = false
    @GestureState(resetTransaction: Transaction(animation: .easeOut(duration: 0.18)))
    private var drawerOffset: CGFloat = 0
    @State private var showsStart = true

    var body: some View {
        navigation
            .accessibilityHidden(showsSplash)
            .allowsHitTesting(!showsSplash)
            .overlay {
                if showsSplash {
                    launchSplash
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .ignoresSafeArea()
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel("Запуск BUBI")
                    .transition(.opacity)
                }
            }
            .task {
                guard showsSplash else { return }
                if reduceMotion { showsSplash = false; return }
                do {
                    splashStartedAt = .now
                    try await Task.sleep(for: .seconds(Self.orbitSeconds))
                } catch { return }
                withAnimation(.easeOut(duration: 0.16)) {
                    showsSplash = false
                }
            }
    }

    private var launchSplash: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 30, paused: reduceMotion)) { frame in
            let elapsed = splashStartedAt.map { frame.date.timeIntervalSince($0) } ?? 0
            let progress = min(1, max(0, elapsed / Self.orbitSeconds))
            BubiLaunchOrbit(progress: progress)
        }
    }

    private var navigation: some View {
        ZStack {
            chatNavigation
                .accessibilityHidden(showsHistory)
                .allowsHitTesting(!showsHistory)
        }
        .overlay { historyDrawer }
        .tint(Theme.palette(for: colorScheme).accent)
        .sheet(isPresented: $settingsOpen) { SettingsView(model: model) }
        .sheet(isPresented: $profileOpen) { ProfileView(model: model) }
        .preferredColorScheme(appearance == "dark" ? .dark : appearance == "light" ? .light : nil)
        .withTheme()
        .task(id: phase) {
            guard phase == .active else { return }
            model.attach(context)
            model.refresh()
        }
    }

    private var chatNavigation: some View {
        NavigationStack(path: $path) {
            ChatView(
                model: model,
                openMenu: { setHistory(open: true) },
                openSettings: { settingsOpen = true },
                openDraft: { path.append(.draft($0)) },
                showsStart: $showsStart
            )
            .environment(\.mascotMotionEnabled,
                         !showsSplash && path.isEmpty && !showsHistory && !settingsOpen && !profileOpen)
            .navigationDestination(for: Route.self) { route in
                switch route {
                case let .draft(id):
                    DraftView(model: model, draftID: id)
                case .documents:
                    ConversationWorkspaceView(
                        settings: model.settings,
                        openSettings: { settingsOpen = true }
                    )
                    .id(model.settings.cacheKey)
                }
            }
        }
    }

    private var historyDrawer: some View {
        GeometryReader { geometry in
            let width = min(390, geometry.size.width * 0.88)
            ZStack(alignment: .leading) {
                if showsHistory {
                    Color.black.opacity(0.35 * max(0, 1 + drawerOffset / max(1, width)))
                        .ignoresSafeArea()
                        .contentShape(Rectangle())
                        .onTapGesture { setHistory(open: false) }
                        .accessibilityHidden(true)
                        .transition(.opacity)

                    ChatHistoryView(
                        model: model,
                        openSession: { id in
                            guard !model.working else { return }
                            setHistory(open: false)
                            showsStart = false
                            model.openSession(id)
                        },
                        openHome: {
                            setHistory(open: false)
                            path.removeAll()
                            showsStart = true
                        },
                        openSettings: { setHistory(open: false); settingsOpen = true },
                        openDocuments: { setHistory(open: false); path.append(.documents) },
                        openProfile: { setHistory(open: false); profileOpen = true },
                        close: { setHistory(open: false) }
                    )
                    .frame(width: width, height: geometry.size.height)
                    .accessibilityAddTraits(.isModal)
                    .accessibilityAction(.escape) { setHistory(open: false) }
                    .offset(x: drawerOffset)
                    .simultaneousGesture(closeDrawerGesture(width: width))
                    .transition(reduceMotion ? .opacity : .move(edge: .leading).combined(with: .opacity))
                    .zIndex(1)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
            .animation(.easeOut(duration: reduceMotion ? 0.12 : 0.24), value: showsHistory)
        }
        .accessibilityHidden(!showsHistory)
        .allowsHitTesting(showsHistory)
        .ignoresSafeArea(.keyboard)
    }

    private func setHistory(open: Bool) {
        showsHistory = open
    }

    private func closeDrawerGesture(width: CGFloat) -> some Gesture {
        DragGesture(minimumDistance: 24, coordinateSpace: .global)
            .updating($drawerOffset) { value, offset, _ in
                let movement = value.translation
                let slidesLeft = -movement.width > abs(movement.height) * 1.6
                offset = !reduceMotion && slidesLeft ? max(-width, movement.width) : 0
            }
            .onEnded { value in
                let movement = value.translation
                guard -movement.width > abs(movement.height) * 1.6,
                      movement.width < -60 else { return }
                setHistory(open: false)
            }
    }
}

private struct BubiLaunchOrbit: View {
    private struct Moon {
        let orbit: Double
        let inclination: Double
        let startingAngle: Double
        let revolutions: Double
        let size: Double
        let color: UInt32

        func angle(_ progress: Double) -> Double {
            startingAngle + progress * revolutions * 2 * .pi
        }

        func offset(at angle: Double) -> CGPoint {
            let x = cos(angle) * orbit
            let y = sin(angle) * orbit * 0.38
            return CGPoint(x: x * cos(inclination) - y * sin(inclination),
                           y: x * sin(inclination) + y * cos(inclination))
        }

        var tint: Color { Theme.color(color) }
    }

    private static let moons: [Moon] = [
        .init(orbit: 87, inclination: -0.43, startingAngle: 0.35, revolutions: 0.82, size: 5.2, color: 0xb5ffdf),
        .init(orbit: 104, inclination: 0.49, startingAngle: 2.8, revolutions: 0.74, size: 7.0, color: 0x58f4ae),
        .init(orbit: 122, inclination: -0.62, startingAngle: 4.1, revolutions: 0.59, size: 4.5, color: 0x77ddd4),
        .init(orbit: 133, inclination: 0.23, startingAngle: 1.9, revolutions: 0.52, size: 3.8, color: 0xd7ffe7)
    ]
    private static let orbitPoints = moons.map { moon in
        (0...60).map { moon.offset(at: Double($0) * 2 * .pi / 60) }
    }

    let progress: Double

    // Hold the planet through most of the orbit, then ease into the dissolve.
    private var dissolve: Double {
        let x = min(1, max(0, (progress - 0.57) / 0.43))
        return x * x * (3 - 2 * x)
    }

    var body: some View {
        ZStack {
            RadialGradient(
                stops: [
                    .init(color: Theme.color(0x146e52), location: 0),
                    .init(color: Theme.color(0x0a4938), location: 0.43),
                    .init(color: Color("LaunchEmerald"), location: 1)
                ],
                center: .center, startRadius: 16, endRadius: 430
            )
            orbitLayer(front: false)
            StartOrbView(diameter: 136, animated: false, showsRings: false)
                .scaleEffect(1 + 0.10 * dissolve)
                .blur(radius: 13 * dissolve)
                .opacity(1 - dissolve)
            orbitLayer(front: true)
            Canvas { context, size in
                let center = CGPoint(x: size.width / 2, y: size.height / 2)
                drawDissolve(in: context, center: center)
            }
        }
        .allowsHitTesting(false)
    }

    private func orbitLayer(front: Bool) -> some View {
        Canvas { context, size in
            let center = CGPoint(x: size.width / 2, y: size.height / 2)
            let alpha = (1 - dissolve) * min(1, 0.55 + progress * 5)

            for (index, moon) in Self.moons.enumerated() {
                if !front {
                    context.stroke(path(Self.orbitPoints[index], around: center), with: .color(moon.tint.opacity(0.18 * alpha)),
                                   lineWidth: 0.8)
                }

                let angle = moon.angle(progress)
                for index in 0..<14 {
                    let start = angle - Double(index) * 0.037
                    let end = start - 0.04
                    guard (sin((start + end) / 2) >= 0) == front else { continue }
                    let strength = pow(1 - Double(index) / 14, 2)
                    context.stroke(path([moon.offset(at: start), moon.offset(at: end)], around: center),
                                   with: .color(moon.tint.opacity(alpha * strength * 0.70)),
                                   style: StrokeStyle(lineWidth: 1.6, lineCap: .round))
                }

                guard (sin(angle) >= 0) == front else { continue }
                let location = moon.offset(at: angle)
                let point = CGPoint(x: center.x + location.x, y: center.y + location.y)
                let radius = moon.size * (0.90 + sin(angle) * 0.23)
                glow(in: context, at: point, radius: radius * 2.5, color: moon.tint, opacity: alpha * 0.58)
                let core = CGPoint(x: point.x - radius * 0.30, y: point.y - radius * 0.34)
                let disk = CGRect(x: point.x - radius, y: point.y - radius, width: radius * 2, height: radius * 2)
                context.fill(Path(ellipseIn: disk), with: .radialGradient(
                    Gradient(colors: [.white.opacity(alpha), moon.tint.opacity(alpha),
                                      Theme.color(0x094337).opacity(alpha)]),
                    center: core, startRadius: 0, endRadius: radius * 1.45
                ))
            }
        }
    }

    private func drawDissolve(in context: GraphicsContext, center: CGPoint) {
        guard dissolve > 0 else { return }
        let alpha = sin(.pi * dissolve) * (1 - 0.25 * dissolve)
        glow(in: context, at: center, radius: 120 + 36 * dissolve,
             color: Theme.color(0x7dffd0), opacity: alpha * 0.20)

        for index in 0..<34 {
            let order = Double(index)
            let angle = order * 2.39996
            let radius = 52 + Double((index * 19) % 31) + dissolve * (32 + Double((index * 13) % 45))
            let rotation = angle + dissolve * 0.40
            let point = CGPoint(x: center.x + cos(rotation) * radius,
                                y: center.y + sin(rotation) * radius * 0.83)
            let size = (1 + Double(index % 5) * 0.37) * (1 - dissolve * 0.45)
            let tint = Theme.color(index.isMultiple(of: 3) ? 0xf0fffb : 0x78ffca)
            glow(in: context, at: point, radius: size * 2.5, color: tint,
                 opacity: alpha * (index.isMultiple(of: 4) ? 0.92 : 0.55))
        }
    }

    private func glow(in context: GraphicsContext, at point: CGPoint, radius: Double,
                      color: Color, opacity: Double) {
        let bounds = CGRect(x: point.x - radius, y: point.y - radius, width: radius * 2, height: radius * 2)
        context.fill(Path(ellipseIn: bounds), with: .radialGradient(
            Gradient(colors: [color.opacity(opacity), color.opacity(opacity * 0.44), .clear]),
            center: point, startRadius: 0, endRadius: radius
        ))
    }

    private func path(_ points: [CGPoint], around center: CGPoint) -> Path {
        Path { path in
            guard let start = points.first else { return }
            path.move(to: CGPoint(x: center.x + start.x, y: center.y + start.y))
            for point in points.dropFirst() {
                path.addLine(to: CGPoint(x: center.x + point.x, y: center.y + point.y))
            }
        }
    }
}
