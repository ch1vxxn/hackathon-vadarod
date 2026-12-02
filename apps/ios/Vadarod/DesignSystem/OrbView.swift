import SwiftUI

struct OrbView: View {
    var diameter: CGFloat = 180
    var usesHeroStyle = false

    var body: some View {
        ZStack {
            Ellipse()
                .strokeBorder(ringColor.opacity(usesHeroStyle ? 0.28 : 0.24), lineWidth: 1)
                .frame(
                    width: diameter * (usesHeroStyle ? 1.36 : 1.45),
                    height: diameter * (usesHeroStyle ? 0.26 : 0.30)
                )
                .rotationEffect(.degrees(usesHeroStyle ? -7 : -6))
                .offset(y: usesHeroStyle ? 0 : diameter * 0.12)

            Ellipse()
                .fill(usesHeroStyle ? heroGlow.opacity(0.35) : orbGreen.opacity(0.22))
                .frame(width: diameter * 0.78, height: diameter * 0.15)
                .blur(radius: usesHeroStyle ? 22 : 17)
                .offset(y: diameter * (usesHeroStyle ? 0.48 : 0.47))

            if usesHeroStyle { heroSphere } else { sphere }

            HStack(spacing: 15) {
                ForEach(0..<2) { _ in
                    Capsule().frame(width: usesHeroStyle ? 13 : 14, height: usesHeroStyle ? 44 : 46)
                }
            }
            .foregroundStyle(.white)
            .offset(y: -diameter * (usesHeroStyle ? 0.04 : 0.055))
        }
        .frame(height: diameter + 16)
        .accessibilityHidden(true)
    }

    private let orbGreen = Color(red: 0.08, green: 0.63, blue: 0.33)
    private let heroGlow = Color(red: 53 / 255, green: 196 / 255, blue: 111 / 255)

    private var ringColor: Color {
        usesHeroStyle ? Color(red: 111 / 255, green: 227 / 255, blue: 155 / 255) : orbGreen
    }

    private var heroSphere: some View {
        Circle()
            .fill(
                RadialGradient(
                    stops: [
                        .init(color: Color(red: 143 / 255, green: 239 / 255, blue: 180 / 255), location: 0),
                        .init(color: Color(red: 76 / 255, green: 203 / 255, blue: 125 / 255), location: 0.25),
                        .init(color: Color(red: 31 / 255, green: 154 / 255, blue: 85 / 255), location: 0.55),
                        .init(color: Color(red: 11 / 255, green: 106 / 255, blue: 60 / 255), location: 0.80),
                        .init(color: Color(red: 8 / 255, green: 73 / 255, blue: 43 / 255), location: 1)
                    ],
                    center: UnitPoint(x: 0.30, y: 0.16),
                    startRadius: 0,
                    endRadius: diameter * 0.89
                )
            )
            .overlay {
                Circle().fill(
                    LinearGradient(colors: [.clear, .black.opacity(0.30)], startPoint: .center, endPoint: .bottom)
                )
            }
            .overlay(alignment: .bottom) {
                Ellipse()
                    .fill(heroGlow.opacity(0.22))
                    .frame(width: diameter * 0.65, height: diameter * 0.16)
                    .blur(radius: 10)
                    .offset(y: diameter * 0.035)
            }
            .overlay(alignment: .topLeading) {
                Ellipse()
                    .fill(.white.opacity(0.35))
                    .frame(width: diameter * 0.55, height: diameter * 0.22)
                    .rotationEffect(.degrees(-35))
                    .blur(radius: 9)
                    .offset(x: diameter * 0.04, y: diameter * 0.14)

                Ellipse()
                    .fill(.white.opacity(0.9))
                    .frame(width: diameter * 0.26, height: diameter * 0.09)
                    .rotationEffect(.degrees(-35))
                    .blur(radius: 0.6)
                    .offset(x: diameter * 0.13, y: diameter * 0.145)
            }
            .clipShape(Circle())
            .overlay {
                Circle().strokeBorder(
                    LinearGradient(
                        colors: [.white.opacity(0.55), heroGlow.opacity(0.2)],
                        startPoint: .topLeading, endPoint: .bottom
                    ),
                    lineWidth: 0.8
                )
            }
            .frame(width: diameter, height: diameter)
    }

    private var sphere: some View {
        Circle()
            .fill(
                RadialGradient(
                    stops: [
                        .init(color: Color(red: 0.56, green: 0.94, blue: 0.72), location: 0),
                        .init(color: orbGreen, location: 0.32),
                        .init(color: Color(red: 0.02, green: 0.37, blue: 0.22), location: 0.57),
                        .init(color: Color(red: 0.01, green: 0.23, blue: 0.15), location: 0.82),
                        .init(color: Color(red: 0.02, green: 0.31, blue: 0.19), location: 1)
                    ],
                    center: UnitPoint(x: 0.29, y: 0.14),
                    startRadius: 0,
                    endRadius: diameter * 0.89
                )
            )
            .overlay {
                Circle()
                    .fill(
                        RadialGradient(
                            stops: [
                                .init(color: .clear, location: 0.65),
                                .init(color: orbGreen.opacity(0.32), location: 0.87),
                                .init(color: orbGreen.opacity(0.76), location: 1)
                            ],
                            center: .center,
                            startRadius: 0,
                            endRadius: diameter * 0.5
                        )
                    )
            }
            .overlay(alignment: .topLeading) {
                Ellipse()
                    .fill(
                        LinearGradient(
                            colors: [.white.opacity(0.86), .white.opacity(0.26), .clear],
                            startPoint: .top, endPoint: .bottom
                        )
                    )
                    .frame(width: diameter * 0.30, height: diameter * 0.115)
                    .rotationEffect(.degrees(-36))
                    .blur(radius: 1.3)
                    .offset(x: diameter * 0.115, y: diameter * 0.14)
            }
            .overlay {
                Circle()
                    .strokeBorder(
                        LinearGradient(
                            colors: [.white.opacity(0.65), orbGreen.opacity(0.32), .white.opacity(0.24)],
                            startPoint: .topLeading, endPoint: .bottomTrailing
                        ),
                        lineWidth: 1
                    )
            }
            .frame(width: diameter, height: diameter)
            .shadow(color: orbGreen.opacity(0.13), radius: 14, y: 7)
    }
}

// MARK: - Start screen orb
struct StartOrbView: View {
    let diameter: CGFloat

    @Environment(\.colorScheme) private var colorScheme
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.mascotPressed) private var reactsToPress
    @Environment(\.mascotMotionEnabled) private var motionEnabled
    @State private var floating = false
    @State private var blinking = false
    var animated = true
    var showsOrbit = false
    var showsRings = true

    private var palette: Theme.HomePalette { Theme.homePalette(for: colorScheme) }
    private var animates: Bool { animated && motionEnabled && !reduceMotion && scenePhase == .active }

    var body: some View {
        ZStack {
            Circle()
                .fill(palette.orbGlow.opacity(0.20))
                .frame(width: diameter * 1.28, height: diameter * 1.28)
                .blur(radius: 22)

            if showsRings {
                ForEach(0..<3, id: \.self) { index in
                    let size = diameter * (1.25 + 0.22 * CGFloat(index))
                    Circle()
                        .strokeBorder(palette.ring, lineWidth: 0.8)
                        .frame(width: size, height: size)
                        .scaleEffect(floating ? 1.08 : 0.91)
                        .opacity(floating ? 0.10 : 0.26)
                        .animation(animates ? .easeInOut(duration: 2.4 + Double(index) * 0.35)
                            .repeatForever(autoreverses: true) : nil, value: floating)
                }
            }

            if showsOrbit {
                Ellipse()
                    .strokeBorder(Theme.color(0xb0ffcd).opacity(0.50), lineWidth: 1)
                    .frame(width: diameter * 1.59, height: diameter * 0.38)
                    .rotationEffect(.degrees(-17))
                    .offset(y: diameter * 0.18)
            }

            ZStack {
                sphere
                appMark
            }
            .scaleEffect(reactsToPress && !reduceMotion ? 0.94 : 1)
            .animation(reduceMotion ? nil : .spring(response: 0.3, dampingFraction: 0.74), value: reactsToPress)
            .offset(y: floating ? -5 : 2)
            .animation(animates ? .easeInOut(duration: 2.4).repeatForever(autoreverses: true) : nil,
                       value: floating)
        }
        .frame(width: diameter * 1.95, height: diameter * 1.95)
        .accessibilityHidden(true)
        .task(id: animates) {
            floating = animates
            blinking = false
            guard animates else { return }
            while !Task.isCancelled {
                do {
                    try await Task.sleep(for: .seconds(4))
                    withAnimation(.easeOut(duration: 0.09)) { blinking = true }
                    try await Task.sleep(for: .milliseconds(95))
                    withAnimation(.easeOut(duration: 0.12)) { blinking = false }
                } catch {
                    return
                }
            }
        }
    }

    private var sphere: some View {
        Circle()
            .fill(
                RadialGradient(
                    stops: [
                        .init(color: Color(red: 193/255, green: 255/255, blue: 218/255), location: 0),
                        .init(color: Color(red: 92/255, green: 232/255, blue: 153/255), location: 0.22),
                        .init(color: palette.orbGlow, location: 0.48),
                        .init(color: Color(red: 8/255, green: 118/255, blue: 68/255), location: 0.78),
                        .init(color: Color(red: 3/255, green: 57/255, blue: 36/255), location: 1)
                    ],
                    center: UnitPoint(x: 0.29, y: 0.18),
                    startRadius: 0,
                    endRadius: diameter * 0.90
                )
            )
            .overlay {
                Circle().fill(
                    LinearGradient(
                        colors: [.clear, .black.opacity(colorScheme == .dark ? 0.42 : 0.28)],
                        startPoint: .center,
                        endPoint: .bottom
                    )
                )
            }
            .overlay {
                if showsOrbit {
                    RadialGradient(colors: [Theme.color(0x77ffa7).opacity(0.66), .clear],
                                   center: UnitPoint(x: 0.72, y: 0.82), startRadius: 0,
                                   endRadius: diameter * 0.27)
                }
            }
            .overlay(alignment: .topLeading) {
                Ellipse()
                    .fill(.white.opacity(0.42))
                    .frame(width: diameter * 0.54, height: diameter * 0.22)
                    .rotationEffect(.degrees(-34))
                    .blur(radius: 9)
                    .offset(x: diameter * 0.08, y: diameter * 0.14)

                Ellipse()
                    .fill(.white.opacity(0.92))
                    .frame(width: diameter * 0.24, height: diameter * 0.085)
                    .rotationEffect(.degrees(-34))
                    .blur(radius: 0.8)
                    .offset(x: diameter * 0.15, y: diameter * 0.14)
            }
            .clipShape(Circle())
            .overlay {
                Circle().strokeBorder(
                    LinearGradient(
                        colors: [.white.opacity(0.68), palette.ring.opacity(0.16)],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    ),
                    lineWidth: 1
                )
            }
            .frame(width: diameter, height: diameter)
            .shadow(color: palette.orbGlow.opacity(0.48), radius: 30)
            .shadow(color: .black.opacity(0.28), radius: 18, y: 12)
    }

    private var appMark: some View {
        HStack(spacing: diameter * 0.09) {
            ForEach(0..<2, id: \.self) { _ in
                Capsule().frame(width: diameter * 0.08, height: diameter * 0.27)
            }
        }
        .foregroundStyle(.white)
        .scaleEffect(x: 1, y: !reduceMotion && (reactsToPress || blinking) ? 0.24 : 1)
        .offset(y: -diameter * 0.03)
    }
}

private struct MascotMotionEnabledKey: EnvironmentKey {
    static let defaultValue = true
}

extension EnvironmentValues {
    var mascotMotionEnabled: Bool {
        get { self[MascotMotionEnabledKey.self] }
        set { self[MascotMotionEnabledKey.self] = newValue }
    }
}


private struct MascotPressedKey: EnvironmentKey {
    static let defaultValue = false
}

private extension EnvironmentValues {
    var mascotPressed: Bool {
        get { self[MascotPressedKey.self] }
        set { self[MascotPressedKey.self] = newValue }
    }
}

struct MascotButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.environment(\.mascotPressed, configuration.isPressed)
    }
}
