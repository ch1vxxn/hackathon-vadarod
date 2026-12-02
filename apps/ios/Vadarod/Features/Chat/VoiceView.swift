import SwiftUI
import AVFAudio

// MARK: - Voice Interface with BUBI animation
struct VoiceView: View {
    let model: ChatViewModel
    @Environment(\.dismiss) var dismiss
    @Environment(\.theme) var theme
    @State private var state: VoiceState = .idle
    @State private var transcript = ""
    @State private var pulseRing = false
    @State private var audioLevel: CGFloat = 0

    enum VoiceState { case idle, listening, thinking, speaking }

    var body: some View {
        ZStack {
            theme.bg.ignoresSafeArea()

            VStack(spacing: 32) {
                Spacer()

                // Close button
                HStack {
                    Button(action: { dismiss() }) {
                        Image(systemName: "chevron.down")
                            .font(.system(size: 20, weight: .semibold))
                            .foregroundStyle(theme.textSecondary)
                            .frame(width: 44, height: 44)
                            .glass(radius: 22)
                    }
                    .buttonStyle(.plain)
                    Spacer()
                }
                .padding(.horizontal, 24)

                // BUBI Orb with audio rings
                ZStack {
                    // Outer ring (animated)
                    Circle()
                        .stroke(theme.accent.opacity(0.2), lineWidth: 1)
                        .frame(width: 260, height: 260)
                        .scaleEffect(pulseRing ? 1.15 : 0.9)
                        .opacity(pulseRing ? 0 : 0.5)
                        .animation(.easeInOut(duration: 1.5).repeatForever(autoreverses: false), value: pulseRing)

                    // Audio-reactive ring
                    Circle()
                        .stroke(theme.accent.opacity(0.15), lineWidth: audioLevel * 2 + 0.5)
                        .frame(width: 220 + audioLevel * 40, height: 220 + audioLevel * 40)
                        .animation(.spring(response: 0.3), value: audioLevel)

                    // BUBI sphere
                    OrbView(diameter: 160, usesHeroStyle: true)
                        .shadow(color: theme.accentGlow, radius: 40, y: 10)
                }
                .frame(height: 260)

                // State text
                VStack(spacing: 8) {
                    Text(stateText).font(.title3.weight(.semibold)).foregroundStyle(theme.text)
                    if !transcript.isEmpty {
                        Text(transcript).font(.subheadline).foregroundStyle(theme.textSecondary)
                            .padding(.horizontal, 24).multilineTextAlignment(.center)
                    }
                }

                Spacer()

                // Microphone button
                Button(action: toggleListening) {
                    Image(systemName: state == .listening ? "stop.circle.fill" : "mic.fill")
                        .font(.system(size: 32))
                        .frame(width: 80, height: 80)
                        .background(Circle().fill(state == .listening ? theme.error : theme.accent))
                        .foregroundStyle(.white)
                }
                .buttonStyle(.plain)
                .scaleEffect(state == .listening ? 1.1 : 1)
                .animation(.spring(response: 0.4).repeatForever(autoreverses: true), value: state)

                Text(state == .listening ? "Нажмите чтобы остановить" : "Нажмите чтобы говорить")
                    .font(.caption).foregroundStyle(theme.textTertiary)

                Spacer()
            }
        }
        .onAppear {
            withAnimation(.easeInOut(duration: 1.5).repeatForever(autoreverses: false)) { pulseRing = true }
            // Simulate audio level for demo
            if model.simulation {
                withAnimation(.spring(response: 0.3).repeatForever(autoreverses: true)) { audioLevel = 1 }
            }
        }
    }

    private var stateText: String {
        switch state {
        case .idle: return "BUBI слушает"
        case .listening: return "Слушаю..."
        case .thinking: return "Обрабатываю..."
        case .speaking: return "BUBI говорит"
        }
    }

    private func toggleListening() {
        withAnimation(.spring(response: 0.3)) {
            switch state {
            case .idle, .speaking:
                state = .listening
                startListening()
            case .listening:
                state = .thinking
                stopListening()
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
                    withAnimation { state = .idle }
                    // Send to chat
                    if !transcript.isEmpty {
                        model.input = transcript
                        model.send(inputMode: "voice")
                        dismiss()
                    }
                }
            case .thinking: break
            }
        }
    }

    private func startListening() {
        // AVAudioSession would be set up here for real implementation
        transcript = ""
    }

    private func stopListening() {
        // Stop audio recording
        transcript = "Запись завершена"
    }
}
