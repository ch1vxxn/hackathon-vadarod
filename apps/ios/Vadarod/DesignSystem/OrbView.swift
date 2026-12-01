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
                    .fill(Theme.mint.opacity(0.22))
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
