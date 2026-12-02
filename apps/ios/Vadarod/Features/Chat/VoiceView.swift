import AVFoundation
import Foundation
import Observation
import Speech

/// Dictates into the composer. Only the composer can send the resulting text.
@MainActor
@Observable
final class ChatDictation {
    var requestingPermission: Bool { attempt != nil && !isListening && !isFinishing }
    private(set) var isListening = false
    private(set) var isFinishing = false
    private(set) var notice: String?
    private let engine = AVAudioEngine()
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "ru-RU"))
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var recognition: SFSpeechRecognitionTask?
    private var interruptionObserver: (any NSObjectProtocol)?
    private var finalization: Task<Void, Never>?
    private var hasTap = false
    private var audioActive = false
    private var attempt: UUID?

    func start(update: @escaping @MainActor @Sendable (String) -> Void) {
        guard attempt == nil else { return }
        let id = UUID()
        attempt = id
        notice = nil
        Task { [weak self] in
            guard self?.attempt == id else { return }
            let microphone = await AVAudioApplication.requestRecordPermission()
            guard self?.attempt == id else { return }
            guard microphone else {
                self?.fail("Разрешите BUBI доступ к микрофону в настройках iPhone.")
                return
            }
            let speech = await withCheckedContinuation { continuation in
                SFSpeechRecognizer.requestAuthorization { @Sendable status in
                    continuation.resume(returning: status)
                }
            }
            guard let self, attempt == id else { return }
            guard speech == .authorized else {
                fail("Разрешите распознавание речи в настройках iPhone.")
                return
            }
            guard let recognizer,
                  recognizer.isAvailable, recognizer.supportsOnDeviceRecognition else {
                fail("Локальная диктовка на русском недоступна на этом устройстве.")
                return
            }
            startCapture(using: recognizer, id: id, update: update)
        }
    }

    private func startCapture(
        using recognizer: SFSpeechRecognizer,
        id: UUID,
        update: @escaping @MainActor @Sendable (String) -> Void
    ) {
        do {
            let audio = AVAudioSession.sharedInstance()
            try audio.setCategory(.record, mode: .measurement)
            try audio.setActive(true, options: [])
            audioActive = true
            let input = engine.inputNode
            let format = input.outputFormat(forBus: 0)
            guard format.sampleRate > 0, format.channelCount > 0 else {
                fail("Микрофон сейчас недоступен.")
                return
            }

            let request = SFSpeechAudioBufferRecognitionRequest()
            request.requiresOnDeviceRecognition = true
            request.shouldReportPartialResults = true
            self.request = request
            Self.installTap(on: input, format: format, request: request)
            hasTap = true
            recognition = recognizer.recognitionTask(with: request) { @Sendable [weak self] result, error in
                let text = result?.bestTranscription.formattedString
                let done = result?.isFinal == true
                let failed = error != nil
                Task { @MainActor in
                    guard let self, self.attempt == id else { return }
                    if let text, !text.isEmpty { update(text) }
                    if done {
                        self.recognition = nil
                        self.stop()
                    } else if failed {
                        self.interrupted()
                    }
                }
            }
            interruptionObserver = NotificationCenter.default.addObserver(
                forName: AVAudioSession.interruptionNotification, object: audio, queue: nil
            ) { [weak self] notification in
                guard let rawType = notification.userInfo?[AVAudioSessionInterruptionTypeKey] as? UInt,
                      AVAudioSession.InterruptionType(rawValue: rawType) == .began else { return }
                Task { @MainActor in
                    guard let self, self.attempt == id, self.isListening else { return }
                    self.interrupted()
                }
            }
            try engine.start()
            isListening = true
        } catch {
            fail("Не удалось включить микрофон. Попробуйте ещё раз.")
        }
    }

    // Audio taps run on an audio thread.
    private nonisolated static func installTap(
        on input: AVAudioInputNode, format: AVAudioFormat, request: SFSpeechAudioBufferRecognitionRequest
    ) {
        input.installTap(onBus: 0, bufferSize: 1024, format: format) { buffer, _ in
            request.append(buffer)
        }
    }

    func finish() {
        guard isListening, let id = attempt else { return }
        isFinishing = true
        stopCapture()
        finalization = Task { [weak self] in
            // Keep the latest partial transcript if Speech sends no final callback.
            try? await Task.sleep(for: .seconds(2))
            guard !Task.isCancelled, let self, self.attempt == id else { return }
            self.stop()
        }
    }

    func stop() {
        guard attempt != nil else { return }
        attempt = nil
        isFinishing = false
        finalization?.cancel()
        finalization = nil
        stopCapture()
        recognition?.cancel()
        recognition = nil
    }

    private func stopCapture() {
        isListening = false
        if let interruptionObserver {
            NotificationCenter.default.removeObserver(interruptionObserver)
            self.interruptionObserver = nil
        }
        if hasTap {
            engine.stop()
            engine.inputNode.removeTap(onBus: 0)
            hasTap = false
        }
        request?.endAudio()
        request = nil
        if audioActive {
            try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
            audioActive = false
        }
    }

    private func interrupted() {
        fail("Диктовка прервалась. Можно продолжить в поле ввода.")
    }

    private func fail(_ message: String) {
        stop()
        notice = message
    }
}
