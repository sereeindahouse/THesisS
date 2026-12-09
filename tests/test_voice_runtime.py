"""Offline voice contracts: bounded decoding, pinned inference and private files.

All model/network/decoder libraries are invented mocks. No test trains a model,
downloads weights, sends student audio, or confirms a human transcript.
"""
import asyncio
import copy
import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import voice_runtime as voice


def profile():
    return {"source_repo": voice.PINNED_SOURCE, "source_revision": voice.PINNED_REVISION,
            "model_sha256": voice.PINNED_SHA256, "development_model_path": "models/fixture",
            "decoding": copy.deepcopy(voice.EXPECTED_DECODING), "device": "cpu", "compute_type": "int8"}


def wav_bytes(seconds=0.02):
    data = io.BytesIO()
    with wave.open(data, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(voice.SAMPLE_RATE)
        handle.writeframes(b"\x00\x00" * int(seconds * voice.SAMPLE_RATE))
    return data.getvalue()


class FakeArray:
    def __init__(self, payload):
        self.payload = payload

    def tobytes(self):
        return self.payload


class FakeFrame:
    def __init__(self, samples, rate=16000, channels=1):
        self.samples, self.sample_rate = samples, rate
        self.layout = types.SimpleNamespace(channels=tuple(range(channels)))
        self.pts = 0

    def to_ndarray(self):
        return FakeArray(b"\x00\x00" * self.samples)


class FakeContainer:
    def __init__(self, frames, duration=None, audio_tracks=1):
        self.frames = frames
        self.yielded = 0
        self.closed = False
        self.streams = types.SimpleNamespace(audio=[types.SimpleNamespace(
            duration=duration, time_base=1)] * audio_tracks)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def decode(self, audio):
        for frame in self.frames:
            self.yielded += 1
            yield frame


class FakeResampler:
    def __init__(self, **kwargs):
        self.kwargs = kwargs

    def resample(self, frame):
        return [] if frame is None else [FakeFrame(int(frame.samples * voice.SAMPLE_RATE / frame.sample_rate))]


def fake_av(container, major=18):
    calls = []

    def open_audio(handle, **kwargs):
        calls.append(kwargs)
        assert isinstance(handle, io.BytesIO)
        return container

    return types.SimpleNamespace(__version__=str(major) + ".0.0", open=open_audio,
                                 audio=types.SimpleNamespace(resampler=types.SimpleNamespace(
                                     AudioResampler=FakeResampler))), calls


class AudioBoundsTests(unittest.TestCase):
    def test_import_works_with_site_packages_disabled(self):
        script = "import sys; sys.path.insert(0, " + repr(str(Path(voice.__file__).parent)) + "); import voice_runtime; print('stdlib-only')"
        result = subprocess.run([sys.executable, "-S", "-c", script], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "stdlib-only")

    def test_container_magic_and_mime_cannot_accept_text_or_playlists(self):
        valid = wav_bytes()
        self.assertEqual(voice._audio_format(valid, "audio/wav;codecs=pcm")[0], "wav")
        self.assertEqual(voice._audio_format(valid, "application/octet-stream")[0], "wav")
        for payload, mime in [(b"#EXTM3U\nhttps://example.org/audio", "audio/wav"),
                              (valid, "audio/webm"), (b"", "audio/wav")]:
            with self.subTest(mime=mime, size=len(payload)):
                with self.assertRaises(voice.VoiceRuntimeError):
                    voice._audio_format(payload, mime)

    def test_oversize_compressed_input_is_rejected_without_decoder(self):
        with self.assertRaises(voice.VoiceRuntimeError) as caught:
            voice._audio_format(b"x" * (voice.MAX_AUDIO_BYTES + 1), "audio/wav")
        self.assertEqual(caught.exception.status, 413)

    def test_webm_without_duration_stops_at_frame_limit_not_end_of_stream(self):
        container = FakeContainer([FakeFrame(16000) for _ in range(100)])
        av, calls = fake_av(container)
        with patch.dict(sys.modules, {"av": av}):
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                voice._decode_pcm(b"fake", "matroska")
        self.assertEqual(caught.exception.code, "audio_too_long")
        self.assertEqual(container.yielded, 31)
        self.assertTrue(container.closed)
        self.assertEqual(calls[0]["format"], "matroska")

    def test_metadata_overlength_rejects_before_decoding(self):
        container = FakeContainer([FakeFrame(16000)], duration=31)
        av, _ = fake_av(container)
        with patch.dict(sys.modules, {"av": av}):
            with self.assertRaises(voice.VoiceRuntimeError):
                voice._decode_pcm(b"fake", "wav")
        self.assertEqual(container.yielded, 0)

    def test_exact_30_seconds_is_valid_and_pyav19_has_no_removed_argument(self):
        container = FakeContainer([FakeFrame(480000)])
        av, calls = fake_av(container, major=19)
        with patch.dict(sys.modules, {"av": av}):
            pcm = voice._decode_pcm(b"fake", "wav")
        self.assertEqual(len(pcm), 960000)
        self.assertNotIn("metadata_errors", calls[0])

    def test_sample_rate_channels_and_audio_track_ambiguity_are_rejected(self):
        for container in (FakeContainer([FakeFrame(100, rate=1000)]),
                          FakeContainer([FakeFrame(100, channels=3)]),
                          FakeContainer([FakeFrame(100)], audio_tracks=2)):
            av, _ = fake_av(container)
            with patch.dict(sys.modules, {"av": av}):
                with self.assertRaises(voice.VoiceRuntimeError):
                    voice._decode_pcm(b"fake", "wav")

    def test_mp4_external_data_references_are_disabled(self):
        container = FakeContainer([FakeFrame(100)])
        av, calls = fake_av(container)
        with patch.dict(sys.modules, {"av": av}):
            voice._decode_pcm(b"fake", "mov")
        self.assertEqual(calls[0]["options"], {"enable_drefs": "0"})


class SpeechPresenceHelperTests(unittest.TestCase):
    def test_local_detector_uses_explicit_options_and_never_crops_input(self):
        waveform = object(); calls=[]
        def timestamps(audio, **kwargs):
            calls.append((audio,kwargs));return [{'start':12,'end':25}]
        fake=types.SimpleNamespace(VadOptions=lambda **kwargs:types.SimpleNamespace(**kwargs),
                                   get_speech_timestamps=timestamps)
        with patch.dict(sys.modules,{'faster_whisper.vad':fake}):result=voice._speech_presence(waveform)
        self.assertIs(calls[0][0],waveform)
        self.assertEqual(calls[0][1]['sampling_rate'],16000)
        options=calls[0][1]['vad_options']
        self.assertEqual((options.threshold,options.neg_threshold,options.min_speech_duration_ms,
                          options.min_silence_duration_ms,options.speech_pad_ms),(.5,None,0,2000,400))
        self.assertEqual(options.max_speech_duration_s,float('inf'))
        self.assertEqual(result['options']['max_speech_duration_s'],'Infinity')
        json.dumps(result,allow_nan=False)
        self.assertTrue(result['any_speech']);self.assertEqual(result['region_count'],1)
        self.assertFalse(result['crops_or_reorders_audio']);self.assertFalse(result['calibrated_confidence'])

    def test_local_detector_failure_is_explicit_and_never_bypassed(self):
        fake=types.SimpleNamespace(VadOptions=lambda **kwargs:kwargs,
            get_speech_timestamps=lambda *args,**kwargs:(_ for _ in ()).throw(RuntimeError('onnx failed')))
        with patch.dict(sys.modules,{'faster_whisper.vad':fake}),self.assertRaises(voice.VoiceRuntimeError) as caught:
            voice._speech_presence(object())
        self.assertEqual(caught.exception.code,'speech_presence_failed')
        self.assertEqual(caught.exception.status,503)


class VoiceRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runtime = voice.VoiceRuntime(self.root)
        self.input = wav_bytes()
        self.pcm = b"\x01\x00" * 320
        self.presence=patch.object(voice,'_speech_presence',return_value=dict(
            voice._speech_presence_policy(),any_speech=True,region_count=1))
        self.presence.start();self.addCleanup(self.presence.stop)

    def tearDown(self):
        self.temp.cleanup()

    def call_transcribe(self, factory=None, choice=None):
        choice = choice or profile()
        fake_model = types.SimpleNamespace(model=types.SimpleNamespace(compute_type="int8_float32"))
        calls = []

        def transcribe(audio, **kwargs):
            calls.append(kwargs)
            return iter([types.SimpleNamespace(start=0, end=0.02, text=" Тест ")]), types.SimpleNamespace(duration=0.02)

        fake_model.transcribe = transcribe
        factory = factory or (lambda *args, **kwargs: fake_model)
        fake = types.SimpleNamespace(WhisperModel=factory)
        with patch.dict(sys.modules, {"faster_whisper": fake}), \
                patch("stt_mn.load_choice", return_value=(choice, self.root / "models/fixture")), \
                patch.object(voice, "_decode_pcm", return_value=self.pcm), \
                patch.object(voice, "_waveform", return_value=[0.0] * 320):
            result = self.runtime.transcribe(self.input, "audio/wav")
        return result, calls

    def test_status_without_models_does_not_load_runtime_or_create_storage(self):
        with patch.object(voice, "_has_module", return_value=False):
            result = self.runtime.status()
        self.assertFalse(result["stt_ready"])
        self.assertFalse(result["tts_ready"])
        self.assertFalse(result["model_loaded"])
        self.assertFalse((self.root / "runtime").exists())
        self.assertFalse(result["model_fingerprint_verified"])
        self.assertEqual(result["effective_decoding"], profile()["decoding"])
        self.assertTrue(result['speech_presence']['enabled'])
        self.assertFalse(result['speech_presence']['whisper_vad_filter'])

    def test_no_speech_stops_before_whisper_loading_or_storage(self):
        for failure in ('no_speech','detector_error'):
            output=dict(voice._speech_presence_policy(),any_speech=False,region_count=0)
            error=voice.VoiceRuntimeError('speech_presence_failed','detector unavailable',503)
            with self.subTest(failure=failure),patch.object(voice,'_decode_pcm',return_value=self.pcm), \
                    patch.object(voice,'_waveform',return_value=[.1]*320), \
                    patch.object(voice,'_speech_presence',return_value=output,
                                 side_effect=error if failure=='detector_error' else None), \
                    patch('stt_mn.load_choice') as load,patch.object(self.runtime,'_save') as save:
                with self.assertRaises(voice.VoiceRuntimeError) as caught:
                    self.runtime.transcribe(self.input,'audio/wav')
                self.assertEqual(caught.exception.code,'audio_no_speech' if failure=='no_speech' else 'speech_presence_failed')
                self.assertEqual(caught.exception.status,400 if failure=='no_speech' else 503)
                load.assert_not_called();save.assert_not_called()
            self.assertIsNone(self.runtime._model)
            self.assertFalse((self.root/'runtime').exists())

    def test_speech_gate_and_whisper_receive_same_full_waveform_and_baseline_decoder(self):
        waveform=[.1,.2,.3,.4]; received=[]
        def detector(audio):
            self.assertIs(audio,waveform)
            return dict(voice._speech_presence_policy(),any_speech=True,region_count=1)
        def transcribe(audio,**kwargs):
            self.assertIs(audio,waveform);self.assertEqual(audio,[.1,.2,.3,.4]);received.append(kwargs)
            return iter([types.SimpleNamespace(start=0,end=.02,text='Test')]),None
        model=types.SimpleNamespace(transcribe=transcribe)
        with patch.dict(sys.modules,{'faster_whisper':types.SimpleNamespace(WhisperModel=lambda *args,**kwargs:model)}), \
                patch('stt_mn.load_choice',return_value=(profile(),self.root/'models/fixture')), \
                patch.object(voice,'_decode_pcm',return_value=self.pcm), \
                patch.object(voice,'_waveform',return_value=waveform), \
                patch.object(voice,'_speech_presence',side_effect=detector):
            result=self.runtime.transcribe(self.input,'audio/wav')
        self.assertEqual(received,[dict(voice._FIXED_DECODING)])
        self.assertFalse(received[0]['vad_filter']);self.assertEqual(received[0]['beam_size'],5)
        self.assertNotIn('hotwords',received[0]);self.assertNotIn('initial_prompt',received[0])
        self.assertTrue(result['speech_presence']['any_speech'])

    def test_voice_and_stt_loaded_hashes_are_frozen_across_disk_edits(self):
        directory = self.root / 'imports'; directory.mkdir()
        for name in voice.VOICE_ARTIFACT_NAMES:
            (directory/name).write_bytes((Path(voice.__file__).parent/name).read_bytes())
        stt_spec = importlib.util.spec_from_file_location('stt_mn',directory/'stt_mn.py')
        stt = importlib.util.module_from_spec(stt_spec); stt_spec.loader.exec_module(stt)
        spec = importlib.util.spec_from_file_location('voice_hash_fixture',directory/'voice_runtime.py')
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'stt_mn':stt}):spec.loader.exec_module(module)
        runtime = module.VoiceRuntime(directory)
        with patch.object(module,'_has_module',return_value=False):before=runtime.status()
        expected = {name:hashlib.sha256((directory/name).read_bytes()).hexdigest() for name in module.VOICE_ARTIFACT_NAMES}
        self.assertEqual(before['loaded_artifact_sha256'],expected)
        for name in module.VOICE_ARTIFACT_NAMES:
            with (directory/name).open('ab') as handle:handle.write(b'\n# post-import edit\n')
        before['loaded_artifact_sha256']['stt_mn.py']='changed by caller'
        before['effective_decoding']['beam_size']=10
        with patch.object(module,'_has_module',return_value=False):after=runtime.status()
        self.assertEqual(after['loaded_artifact_sha256'],expected)
        self.assertEqual(after['effective_decoding']['beam_size'],5)
        self.assertTrue(all(after['loaded_artifact_sha256'][name]!=hashlib.sha256((directory/name).read_bytes()).hexdigest()
                            for name in module.VOICE_ARTIFACT_NAMES))

    def test_stt_imported_before_voice_cannot_be_fingerprinted_as_edited_disk_code(self):
        directory=self.root/'stale_import';directory.mkdir()
        stt_path=directory/'stt_mn.py';stt_path.write_bytes((Path(voice.__file__).parent/'stt_mn.py').read_bytes())
        spec=importlib.util.spec_from_file_location('stt_mn',stt_path)
        stt=importlib.util.module_from_spec(spec);spec.loader.exec_module(stt)
        stt_path.write_text(stt_path.read_text(encoding='utf-8').replace('return choice, path','return choice, path.resolve()'),encoding='utf-8')
        (directory/'voice_runtime.py').write_bytes(Path(voice.__file__).read_bytes())
        spec=importlib.util.spec_from_file_location('voice_stale_stt_fixture',directory/'voice_runtime.py')
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,{'stt_mn':stt}):spec.loader.exec_module(module)
        self.assertIsNone(module._LOADED_ARTIFACT_SHA256['stt_mn.py'])

    def test_local_pinned_model_and_exact_decoder_keep_draft_text_unconfirmed(self):
        init = []

        def factory(path, **kwargs):
            init.append((path, kwargs))
            return types.SimpleNamespace(model=types.SimpleNamespace(compute_type="int8_float32"),
                                         transcribe=lambda *args, **kwargs: (
                                             iter([types.SimpleNamespace(start=0, end=.02, text="Тест")]), None))

        result, _ = self.call_transcribe(factory=factory)
        self.assertEqual(init[0][1], {"device": "cpu", "compute_type": "int8", "local_files_only": True})
        self.assertEqual(result["decoding"], voice.EXPECTED_DECODING)
        self.assertEqual(result["text"], "Тест")
        self.assertFalse(result["reference_confirmed"])
        self.assertFalse(result["accuracy_measured"])
        self.assertEqual(result["input_sha256"], hashlib.sha256(self.input).hexdigest())
        self.assertFalse(result["fine_tuning_performed"])
        self.assertEqual(result['loaded_artifact_sha256'],dict(voice._LOADED_ARTIFACT_SHA256))
        self.assertEqual(result['effective_decoding'],result['decoding'])
        self.assertTrue(result['model_loaded'])
        self.assertTrue(result['model_fingerprint_verified'])
        self.assertEqual(result['model_fingerprint']['actual_compute_type'],'int8_float32')

    def test_loaded_model_metadata_does_not_follow_later_profile_or_return_value_mutations(self):
        selected=profile()
        first,calls=self.call_transcribe(choice=selected)
        selected['source_repo']='another model'
        selected['decoding']['beam_size']=10
        first['model_fingerprint']['source_repo']='caller mutation'
        first['effective_decoding']['beam_size']=10
        with patch.object(voice,'_has_module',return_value=False):status=self.runtime.status()
        self.assertEqual(status['model_fingerprint']['source_repo'],voice.PINNED_SOURCE)
        self.assertEqual(status['effective_decoding']['beam_size'],5)
        self.assertTrue(status['model_loaded'])
        self.assertEqual(calls[0],voice.EXPECTED_DECODING)

    def test_profile_revision_or_decoder_changes_stop_before_model_creation(self):
        for field, value in [("source_revision", "wrong"), ("decoding", {"language": "en"}),
                             ("device", "cuda"), ("model_sha256", "wrong")]:
            changed = profile()
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.call_transcribe(choice=changed, factory=lambda *args, **kwargs: self.fail("must not instantiate"))
            self.assertEqual(caught.exception.code, "stt_profile_changed")

    def test_failed_checksum_is_reported_and_does_not_persist_audio(self):
        with patch.object(voice, "_decode_pcm", return_value=self.pcm), \
                patch.object(voice, "_waveform", return_value=[]), \
                patch("stt_mn.load_choice", side_effect=ValueError("checksum differs")):
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.runtime.transcribe(self.input, "audio/wav")
        self.assertEqual(caught.exception.code, "stt_model_verification")
        self.assertFalse((self.root / "runtime").exists())

    def test_overlength_fails_before_model_hash_or_load(self):
        with patch.object(voice, "_decode_pcm", side_effect=voice.VoiceRuntimeError("audio_too_long", "limit")), \
                patch("stt_mn.load_choice", side_effect=AssertionError("must not inspect model")):
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.runtime.transcribe(self.input, "audio/wav")
        self.assertEqual(caught.exception.code, "audio_too_long")

    def test_exact_digital_silence_is_rejected_without_changing_quiet_nonzero_policy(self):
        with patch.object(voice, "_decode_pcm", return_value=b"\x00\x00" * 320), \
                patch.object(voice, "_speech_presence") as detector, \
                patch("stt_mn.load_choice", side_effect=AssertionError("must not inspect model")):
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.runtime.transcribe(self.input, "audio/wav")
        self.assertEqual(caught.exception.code, "audio_silent")
        detector.assert_not_called()
        self.assertFalse((self.root / "runtime").exists())
        result, _ = self.call_transcribe()
        self.assertTrue(result["speech_text_available"])
        self.assertFalse(result["decoding"]["vad_filter"])

    def test_empty_model_output_is_retained_as_empty_and_not_claimed_as_recognized_speech(self):
        def factory(*args, **kwargs):
            return types.SimpleNamespace(transcribe=lambda *args, **kwargs: (iter([]), None))

        result, _ = self.call_transcribe(factory=factory)
        self.assertEqual(result["text"], "")
        self.assertFalse(result["speech_text_available"])
        self.assertIn("гарсангүй", result["message"])
        self.assertFalse(result["reference_confirmed"])

    def test_loaded_model_is_reused_and_lazy_segments_are_consumed_under_lock(self):
        count = []

        def segments():
            self.assertTrue(self.runtime._model_lock.locked())
            time.sleep(.001)
            yield types.SimpleNamespace(start=0, end=.02, text="Тест")

        def factory(*args, **kwargs):
            count.append(1)
            return types.SimpleNamespace(transcribe=lambda *args, **kwargs: (segments(), None))

        first, _ = self.call_transcribe(factory=factory)
        second, _ = self.call_transcribe(factory=lambda *args, **kwargs: self.fail("reload"))
        self.assertEqual(len(count), 1)
        self.assertGreater(first["transcription_seconds"], 0.001)
        self.assertEqual(second["model_load_seconds"], 0.0)

    def test_concurrent_transcriptions_load_once_and_do_not_share_active_decoder(self):
        barrier = threading.Barrier(2)
        created, results, errors, active = [], [], [], []

        def decode(*args):
            barrier.wait(timeout=2)
            return self.pcm

        def segments():
            self.assertEqual(len(active), 0)
            active.append(1)
            time.sleep(.005)
            yield types.SimpleNamespace(start=0, end=.02, text="Тест")
            active.pop()

        def factory(*args, **kwargs):
            created.append(1)
            time.sleep(.005)
            return types.SimpleNamespace(transcribe=lambda *args, **kwargs: (segments(), None))

        def request():
            try:
                results.append(self.runtime.transcribe(self.input, "audio/wav"))
            except Exception as exc:
                errors.append(exc)

        with patch.dict(sys.modules, {"faster_whisper": types.SimpleNamespace(WhisperModel=factory)}), \
                patch("stt_mn.load_choice", return_value=(profile(), self.root / "models/fixture")), \
                patch.object(voice, "_decode_pcm", side_effect=decode), \
                patch.object(voice, "_waveform", return_value=[0.0] * 320):
            threads = [threading.Thread(target=request) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=2)
        self.assertFalse(errors)
        self.assertEqual(len(results), 2)
        self.assertEqual(len(created), 1)
        self.assertEqual(len({result["id"] for result in results}), 2)
        self.assertTrue(any(result["queue_wait_seconds"] > .003 for result in results))

    def test_transcription_persists_sanitized_wav_and_reset_preserves_original(self):
        original = self.root / "audio" / "q01.wav"
        original.parent.mkdir()
        original.write_bytes(self.input)
        result, _ = self.call_transcribe()
        saved, mime = self.runtime.audio(result["id"])
        self.assertEqual(mime, "audio/wav")
        with wave.open(io.BytesIO(saved), "rb") as handle:
            self.assertEqual((handle.getnchannels(), handle.getframerate()), (1, 16000))
        self.assertEqual(self.runtime.reset([result["id"], result["id"]])["deleted_count"], 1)
        self.assertEqual(original.read_bytes(), self.input)
        with self.assertRaises(voice.VoiceRuntimeError) as caught:
            self.runtime.audio(result["id"])
        self.assertEqual(caught.exception.status, 404)

    def test_audio_id_and_reset_reject_traversal_before_mutating_any_valid_file(self):
        result, _ = self.call_transcribe()
        for bad in ("../q01.wav", "A" * 32, "0" * 32 + ".mp3", None):
            with self.subTest(id=bad), self.assertRaises(voice.VoiceRuntimeError):
                self.runtime.reset([result["id"], bad])
            self.assertTrue(self.runtime.audio(result["id"])[0])
        self.assertEqual(self.runtime.reset(["0" * 32])["deleted_count"], 0)

    def test_restart_cannot_serve_another_runtime_session_audio(self):
        result, _ = self.call_transcribe()
        other = voice.VoiceRuntime(self.root)
        with self.assertRaises(voice.VoiceRuntimeError):
            other.audio(result["id"])
        self.assertEqual(other.reset([result["id"]])["deleted_count"], 0)
        self.assertTrue(self.runtime.audio(result["id"])[0])

    def test_tts_only_sends_selected_text_and_keeps_generated_audio_private(self):
        calls = []

        async def edge(text, selected):
            calls.append((text, selected))
            return b"ID3fake-mp3"

        with patch.object(voice, "_edge_audio", side_effect=edge):
            result = self.runtime.synthesize(" Тестийн текст. ", "mn-MN-YesuiNeural")
        self.assertEqual(calls, [("Тестийн текст.", "mn-MN-YesuiNeural")])
        self.assertEqual(self.runtime.audio(result["id"]), (b"ID3fake-mp3", "audio/mpeg"))
        self.assertTrue(result["audio_synthesized"])
        self.assertFalse(result["text_generated"])
        self.assertFalse(result["human_quality_accepted"])
        self.assertIn("онлайн", result["online_notice"])

    def test_repeat_tts_reuses_exact_audio_but_owns_distinct_deletable_ids(self):
        async def edge(*args):return b'ID3cached-audio'
        with patch.object(voice,'_edge_audio',side_effect=edge) as network:
            first=self.runtime.synthesize('Текст 1.',voice.ALLOWED_VOICES[0])
            second=self.runtime.synthesize('Текст 1.',voice.ALLOWED_VOICES[0])
            self.assertEqual(network.call_count,1)
            self.assertFalse(first['cache_hit']);self.assertTrue(second['cache_hit'])
            self.assertFalse(second['provider_request'])
            self.assertNotEqual(first['id'],second['id'])
            self.runtime.reset([first['id']])
            self.assertEqual(self.runtime.audio(second['id'])[0],b'ID3cached-audio')
            self.runtime.synthesize('Текст 2.',voice.ALLOWED_VOICES[0])
            self.runtime.synthesize('Текст 1.',voice.ALLOWED_VOICES[1])
            self.assertEqual(network.call_count,3)

    def test_tts_cache_expires_and_full_session_reset_clears_it(self):
        async def edge(*args):return b'ID3fixture'
        with patch.object(voice,'_edge_audio',side_effect=edge) as network:
            first=self.runtime.synthesize('Давтах текст.',voice.ALLOWED_VOICES[0])
            key=next(iter(self.runtime._tts_cache));created,audio,details=self.runtime._tts_cache[key]
            self.runtime._tts_cache[key]=(created-voice.TTS_CACHE_SECONDS,audio,details)
            second=self.runtime.synthesize('Давтах текст.',voice.ALLOWED_VOICES[0])
            self.assertFalse(second['cache_hit']);self.assertEqual(network.call_count,2)
            self.runtime.reset([first['id'],second['id']])
            self.assertFalse(self.runtime._tts_cache)
            self.runtime.synthesize('Давтах текст.',voice.ALLOWED_VOICES[0])
            self.assertEqual(network.call_count,3)

    def test_tts_cache_is_bounded_and_does_not_cache_provider_failure(self):
        async def edge(*args):return b'ID3fixture'
        with patch.object(voice,'_edge_audio',side_effect=edge),patch.object(voice,'MAX_TTS_CACHE_ITEMS',2):
            for i in range(3):self.runtime.synthesize('Текст '+str(i),voice.ALLOWED_VOICES[0])
            self.assertEqual(len(self.runtime._tts_cache),2)
        with patch.object(voice,'_edge_audio',side_effect=RuntimeError('offline')):
            with self.assertRaises(voice.VoiceRuntimeError):self.runtime.synthesize('Шинэ текст.',voice.ALLOWED_VOICES[0])
        self.assertEqual(len(self.runtime._tts_cache),2)

    def test_tts_concurrent_identical_requests_make_one_provider_call(self):
        calls=[];results=[];errors=[]
        async def edge(*args):calls.append(args);await asyncio.sleep(0.02);return b'ID3fixture'
        def request():
            try:results.append(self.runtime.synthesize('Ижил текст.',voice.ALLOWED_VOICES[0]))
            except Exception as error:errors.append(error)
        with patch.object(voice,'_edge_audio',side_effect=edge):
            threads=[threading.Thread(target=request) for _ in range(2)]
            for thread in threads:thread.start()
            for thread in threads:thread.join(timeout=2)
        self.assertEqual(errors,[]);self.assertEqual(len(calls),1)
        self.assertEqual(len({result['id'] for result in results}),2)

    def test_recognition_review_warns_without_rewriting_text_or_claiming_accuracy(self):
        quiet=(10).to_bytes(2,'little',signed=True)*100
        self.assertIn('quiet_recording',voice._recognition_review(quiet,[])['flags'])
        clipped=(32767).to_bytes(2,'little',signed=True)*100
        self.assertIn('clipped_recording',voice._recognition_review(clipped,[])['flags'])
        normal=(3000).to_bytes(2,'little',signed=True)*100
        rows=[dict(avg_logprob=-1.2,no_speech_prob=.7,compression_ratio=2.8)]
        result=voice._recognition_review(normal,rows)
        self.assertEqual(result['flags'],['low_decoder_score','uncertain_speech','repetitive_output'])
        self.assertFalse(result['calibrated_confidence']);self.assertFalse(result['changes_transcript'])
        self.assertFalse(voice._recognition_review(normal,[dict(avg_logprob=float('nan'))])['flags'])

    def test_service_rejection_is_specific_sanitized_and_not_blindly_retried(self):
        class Rejected(Exception):
            status = 403

        async def rejected(text, selected):
            raise Rejected("private-text secret-token wss://example.invalid/")

        with patch.object(voice, "_edge_audio", side_effect=rejected) as network:
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.runtime.synthesize("Хувийн тестийн текст", voice.ALLOWED_VOICES[0])
        self.assertEqual(network.call_count, 1)
        self.assertEqual(caught.exception.code, "tts_service_rejected")
        self.assertEqual(caught.exception.status, 503)
        state = self.runtime.status()
        self.assertEqual(state["tts_last_attempt"]["service_http_status"], 403)
        self.assertFalse(state["tts_last_attempt"]["success"])
        serialized = json.dumps(state, ensure_ascii=False) + str(caught.exception)
        for private in ("private-text", "secret-token", "Хувийн тестийн текст", "wss://"):
            self.assertNotIn(private, serialized)
        self.assertFalse((self.root / "runtime").exists())

    def test_rate_limit_then_success_updates_last_attempt_without_false_quality_claim(self):
        class RateLimited(Exception):
            status = 429

        async def limited(text, selected):
            raise RateLimited("busy")

        with patch.object(voice, "_edge_audio", side_effect=limited):
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.runtime.synthesize("Тест", voice.ALLOWED_VOICES[0])
        self.assertEqual(caught.exception.code, "tts_rate_limited")

        async def recovered(text, selected):
            return b"ID3fixture"

        with patch.object(voice, "_edge_audio", side_effect=recovered):
            result = self.runtime.synthesize("Тест", voice.ALLOWED_VOICES[0])
        last = self.runtime.status()["tts_last_attempt"]
        self.assertTrue(last["success"])
        self.assertIsNone(last["error_code"])
        self.assertIsNone(last["service_http_status"])
        self.assertFalse(last["is_current_availability_guarantee"])
        self.assertFalse(result["human_quality_accepted"])

    def test_voice_status_distinguishes_dependencies_from_unchecked_online_service(self):
        with patch.object(voice, "_edge_audio", side_effect=AssertionError("network probe")):
            state = self.runtime.status()
        self.assertTrue(state["tts_ready_checks_dependencies_only"])
        self.assertEqual(state["tts_ready"], state["tts_dependency_ready"])
        self.assertIsNone(state["tts_last_attempt"])

    def test_unsupported_voice_empty_text_and_long_text_never_call_service(self):
        for text, selected in (("Тест", "en-US-AriaNeural"), (" ", voice.ALLOWED_VOICES[0]),
                               ("x" * 2001, voice.ALLOWED_VOICES[0])):
            with patch.object(voice, "_edge_audio", side_effect=AssertionError("network")):
                with self.assertRaises(voice.VoiceRuntimeError):
                    self.runtime.synthesize(text, selected)

    def test_tts_timeout_keeps_no_partial_file_and_reports_504(self):
        cancelled = []

        async def edge(text, selected):
            try:
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                cancelled.append(True)
                raise

        with patch.object(voice, "TTS_TIMEOUT_SECONDS", .002), \
                patch.object(voice, "_edge_audio", side_effect=edge):
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.runtime.synthesize("Тест", voice.ALLOWED_VOICES[0])
        self.assertEqual(caught.exception.status, 504)
        self.assertEqual(cancelled, [True])
        self.assertFalse((self.root / "runtime").exists())

    def test_session_capacity_is_enforced_before_network_or_inference(self):
        with patch.object(voice, "MAX_SESSION_ITEMS", 1):
            self.call_transcribe()
            with patch.object(voice, "_edge_audio", side_effect=AssertionError("network")):
                with self.assertRaises(voice.VoiceRuntimeError) as caught:
                    self.runtime.synthesize("Тест", voice.ALLOWED_VOICES[0])
        self.assertEqual(caught.exception.code, "voice_session_full")

    def test_edge_stream_byte_limit_is_applied_before_audio_persistence(self):
        class Communicate:
            def __init__(self, *args):
                pass

            async def stream(self):
                yield {"type": "WordBoundary", "text": "metadata ignored"}
                yield {"type": "audio", "data": b"1234"}
                yield {"type": "audio", "data": b"5678"}

        with patch.dict(sys.modules, {"edge_tts": types.SimpleNamespace(Communicate=Communicate)}), \
                patch.object(voice, "MAX_TTS_BYTES", 6):
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.runtime.synthesize("Тест", voice.ALLOWED_VOICES[0])
        self.assertEqual(caught.exception.code, "tts_size_limit")
        self.assertFalse((self.root / "runtime").exists())


    def test_a_long_chat_keeps_speaking_by_dropping_the_oldest_reply(self):
        # 11/28 (3), the user: «Сонсох» stopped working after many replies in a long chat (voice_session_full).
        async def edge(*args): return b'ID3fixture'
        with patch.object(voice, '_edge_audio', side_effect=edge), patch.object(voice, 'MAX_SESSION_ITEMS', 2):
            ids = [self.runtime.synthesize('Текст ' + str(i), voice.ALLOWED_VOICES[0])['id'] for i in range(4)]
        self.assertEqual(list(self.runtime._records), ids[-2:])
        self.runtime.audio(ids[-1])


_ORIGINAL_DECODE = voice._decode_pcm


class FakeGemini:
    """Invented cloud STT stand-in; counts calls, never touches the network."""

    def __init__(self, error=None):
        self.calls = 0
        self.error = error

    def transcribe(self, wav, *, consent, live):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return {"text": "Сургалтын алба хаана байдаг вэ", "model": "fixture",
                "detected_language_codes": ["mn-MN"]}

    def status(self):
        return {"configured": False}


class VoiceNoticeAndLimitTests(unittest.TestCase):
    """2026-12-09, «Вэбсайт болгох судалгаа» 3.4-9, 10, 11 and 3.6."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.runtime = voice.VoiceRuntime(self.root)
        self.runtime.gemini = FakeGemini()
        self.pcm = b"\x01\x00" * 320
        decode = patch.object(voice, "_decode_pcm", return_value=self.pcm)
        decode.start()
        self.addCleanup(decode.stop)

    def write_limits(self, **values):
        settings = dict(enabled=True, stt_per_day=0, tts_per_day=0)
        settings.update(values)
        path = self.root / "config" / "voice-limits.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings), encoding="utf-8")

    def stt(self):
        return self.runtime.transcribe_gemini(wav_bytes(), "audio/wav", consent=True)

    def test_notice_tells_the_real_cloud_flow_and_status_shape_is_kept(self):
        self.assertNotIn("локал", voice.ONLINE_NOTICE)
        for word in ("Google", "Gemini", "Edge", "онлайн", "түр хадгална"):
            self.assertIn(word, voice.ONLINE_NOTICE)
        status = self.runtime.status()
        self.assertEqual(status["online_notice"], voice.ONLINE_NOTICE)
        self.assertNotIn("voice_limits", status)

    def test_shipped_config_is_off_with_no_limits(self):
        repository = Path(__file__).resolve().parents[1]
        settings = json.loads((repository / "config" / "voice-limits.json").read_text(encoding="utf-8"))
        self.assertIs(settings["enabled"], False)
        self.assertEqual((settings["stt_per_day"], settings["tts_per_day"]), (0, 0))
        self.assertIsNone(voice.DailyVoiceLimits(repository).settings())

    def test_without_config_nothing_is_counted_or_written(self):
        async def edge(text, selected): return b"ID3" + text.encode("utf-8")
        with patch.object(voice, "_edge_audio", side_effect=edge):
            for index in range(5):
                self.runtime.synthesize("Текст " + str(index), voice.ALLOWED_VOICES[0])
        for _ in range(3):
            self.stt()
        self.assertEqual(self.runtime.gemini.calls, 3)
        self.assertFalse((self.root / voice.VOICE_USAGE_FILE).exists())

    def test_disabled_config_ignores_limits(self):
        self.write_limits(enabled=False, stt_per_day=1)
        self.stt()
        self.stt()
        self.assertEqual(self.runtime.gemini.calls, 2)
        self.assertFalse((self.root / voice.VOICE_USAGE_FILE).exists())

    def test_tts_daily_limit_refuses_new_speech_but_cache_hits_stay_free(self):
        self.write_limits(tts_per_day=2)
        async def edge(text, selected): return b"ID3" + text.encode("utf-8")
        with patch.object(voice, "_edge_audio", side_effect=edge) as network:
            self.runtime.synthesize("Нэг.", voice.ALLOWED_VOICES[0])
            self.runtime.synthesize("Хоёр.", voice.ALLOWED_VOICES[0])
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.runtime.synthesize("Гурав.", voice.ALLOWED_VOICES[0])
            cached = self.runtime.synthesize("Нэг.", voice.ALLOWED_VOICES[0])
        self.assertEqual(network.call_count, 2)
        self.assertTrue(cached["cache_hit"])
        self.assertEqual(caught.exception.code, voice.DAILY_LIMIT_CODE)
        self.assertEqual(caught.exception.status, 429)
        self.assertEqual(str(caught.exception), voice.DAILY_LIMIT_MESSAGES["tts"])
        # STT keeps its own, separate total.
        self.stt()
        self.assertEqual(self.runtime.gemini.calls, 1)

    def test_stt_daily_limit_counts_only_calls_sent_to_the_cloud(self):
        self.write_limits(stt_per_day=1)
        with self.assertRaises(voice.VoiceRuntimeError) as refused:
            self.runtime.transcribe_gemini(wav_bytes(), "audio/wav", consent=False)
        self.assertEqual(refused.exception.code, "gemini_consent")
        self.stt()
        with self.assertRaises(voice.VoiceRuntimeError) as caught:
            self.stt()
        self.assertEqual(self.runtime.gemini.calls, 1)
        self.assertEqual(caught.exception.code, "daily_limit_reached")
        self.assertEqual(str(caught.exception), voice.DAILY_LIMIT_MESSAGES["stt"])
        self.assertNotRegex(str(caught.exception), "[A-Za-z]")

    def test_local_refusals_and_cached_results_use_none_of_the_day(self):
        # 2026-12-09: busy or cooling down after a 429 — refused before any request leaves the machine.
        from gemini_stt_runtime import GeminiSTTError
        self.write_limits(stt_per_day=1)
        for code in ("gemini_busy", "gemini_not_ready"):
            self.runtime.gemini = FakeGemini(GeminiSTTError(code, "Түр хүлээнэ үү."))
            with self.assertRaises(voice.VoiceRuntimeError) as refused:
                self.stt()
            self.assertNotEqual(refused.exception.code, "daily_limit_reached")
        self.runtime.gemini = FakeGemini()
        self.runtime.gemini.transcribe = lambda wav, consent, live: {
            "text": "Номын сан хаана вэ", "model": "fixture", "detected_language_codes": ["mn-MN"],
            "provider_call_performed": False}
        self.stt()
        self.runtime.gemini = FakeGemini()
        self.stt()                                       # the one real call of the day
        with self.assertRaises(voice.VoiceRuntimeError) as caught:
            self.stt()
        self.assertEqual(caught.exception.code, "daily_limit_reached")

    def test_a_config_saved_with_a_bom_still_reads(self):
        path = self.root / "config" / "voice-limits.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(dict(enabled=False, stt_per_day=0, tts_per_day=0)), encoding="utf-8-sig")
        self.assertIsNone(voice.DailyVoiceLimits(self.root).settings())
        self.stt()
        self.assertEqual(self.runtime.gemini.calls, 1)

    def test_day_turns_over_at_ulaanbaatar_midnight(self):
        self.write_limits(stt_per_day=1)
        moments = [voice.datetime(2026, 12, 9, 15, 59, 59, tzinfo=voice.timezone.utc)]
        limits = voice.DailyVoiceLimits(self.root, clock=lambda: moments[0])
        self.assertEqual(limits.reserve("stt")["day"], "2026-12-09")
        with self.assertRaises(voice.VoiceRuntimeError):
            limits.reserve("stt")
        moments[0] = voice.datetime(2026, 12, 9, 16, 0, 0, tzinfo=voice.timezone.utc)
        self.assertEqual(limits.reserve("stt")["day"], "2026-12-10")
        self.assertEqual(voice.ulaanbaatar_day(moments[0]), "2026-12-10")

    def test_saved_total_survives_a_restart_on_the_same_day_only(self):
        self.write_limits(tts_per_day=2)
        moment = [voice.datetime(2026, 12, 9, 3, 0, tzinfo=voice.timezone.utc)]
        clock = lambda: moment[0]
        voice.DailyVoiceLimits(self.root, clock=clock).reserve("tts")
        voice.DailyVoiceLimits(self.root, clock=clock).reserve("tts")
        with self.assertRaises(voice.VoiceRuntimeError):
            voice.DailyVoiceLimits(self.root, clock=clock).reserve("tts")
        saved = json.loads((self.root / voice.VOICE_USAGE_FILE).read_text(encoding="utf-8"))
        self.assertEqual(saved, {"day": "2026-12-09", "stt": 0, "tts": 2})
        moment[0] = voice.datetime(2026, 12, 10, 3, 0, tzinfo=voice.timezone.utc)
        self.assertEqual(voice.DailyVoiceLimits(self.root, clock=clock).reserve("tts")["used"], 1)

    def test_zero_means_no_limit_while_enabled(self):
        self.write_limits(stt_per_day=0)
        for _ in range(4):
            self.stt()
        self.assertEqual(self.runtime.gemini.calls, 4)

    def test_broken_config_refuses_cloud_calls_with_a_plain_message(self):
        for broken in ("{", json.dumps({"enabled": "yes", "stt_per_day": 1, "tts_per_day": 1}),
                       json.dumps({"enabled": True, "stt_per_day": -1, "tts_per_day": 0}),
                       json.dumps({"enabled": True, "stt_per_day": True, "tts_per_day": 0})):
            path = self.root / "config" / "voice-limits.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(broken, encoding="utf-8")
            with self.assertRaises(voice.VoiceRuntimeError) as caught:
                self.stt()
            self.assertEqual(caught.exception.code, "voice_limits_config")
            self.assertEqual(caught.exception.status, 503)
        self.assertEqual(self.runtime.gemini.calls, 0)

    def test_parallel_requests_never_pass_the_limit(self):
        self.write_limits(stt_per_day=5)
        limits = voice.DailyVoiceLimits(self.root)
        passed, refused = [], []
        barrier = threading.Barrier(20)

        def worker():
            barrier.wait()
            try:
                passed.append(limits.reserve("stt"))
            except voice.VoiceRuntimeError as error:
                refused.append(error.code)

        threads = [threading.Thread(target=worker) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(passed), 5)
        self.assertEqual(refused, ["daily_limit_reached"] * 15)
        self.assertEqual(sorted(item["used"] for item in passed), [1, 2, 3, 4, 5])

    def test_gemini_429_has_a_stable_code_and_plain_message(self):
        from gemini_stt_runtime import GeminiSTTError
        self.runtime.gemini = FakeGemini(GeminiSTTError("http_429", "Gemini-ийн үнэгүй квот хүрсэн (429)."))
        with self.assertRaises(voice.VoiceRuntimeError) as caught:
            self.stt()
        self.assertEqual((caught.exception.code, caught.exception.status), ("gemini_http_429", 429))
        self.assertEqual(str(caught.exception), voice.GEMINI_RATE_LIMIT_MESSAGE)
        self.assertNotRegex(str(caught.exception), "[A-Za-z0-9]")

    def test_other_gemini_errors_keep_their_code_status_and_message(self):
        from gemini_stt_runtime import GeminiSTTError
        self.runtime.gemini = FakeGemini(GeminiSTTError("provider_failed", "Gemini танилт амжилтгүй."))
        with self.assertRaises(voice.VoiceRuntimeError) as caught:
            self.stt()
        self.assertEqual((caught.exception.code, caught.exception.status), ("gemini_provider_failed", 503))
        self.assertEqual(str(caught.exception), "Gemini танилт амжилтгүй.")

    def test_too_long_recording_has_a_stable_code_and_plain_message(self):
        for container in (FakeContainer([FakeFrame(16000)], duration=31),
                          FakeContainer([FakeFrame(16000) for _ in range(40)])):
            av, _ = fake_av(container)
            with patch.dict(sys.modules, {"av": av}):
                with self.assertRaises(voice.VoiceRuntimeError) as caught:
                    _ORIGINAL_DECODE(b"fake", "wav")
            self.assertEqual((caught.exception.code, caught.exception.status), ("audio_too_long", 400))
            self.assertEqual(str(caught.exception), voice.AUDIO_TOO_LONG_MESSAGE)
            # The page and its UI harness show this first sentence verbatim.
            self.assertTrue(str(caught.exception).startswith("Бичлэг 30 секундээс урт байна."))


if __name__ == "__main__":
    unittest.main()
