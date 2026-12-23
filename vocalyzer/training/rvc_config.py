"""Constantes RVC v2 / 48 kHz (configs/v2/48k.json du projet d'origine)."""
SR, HOP, N_FFT, N_MELS, SEGMENT = 48000, 480, 2048, 128, 17280
C_MEL, C_KL = 45.0, 1.0


def model_config(n_speakers: int = 109) -> list:
    return [N_FFT // 2 + 1, 32, 192, 192, 768, 2, 6, 3, 0, "1", [3, 7, 11],
            [[1, 3, 5]] * 3, [12, 10, 2, 2], 512, [24, 20, 4, 4], n_speakers, 256, SR]
