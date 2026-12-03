"""Unit Test Otomasi Sistem Consciousness Mooie AI (6 Metode Kognitif).

Menguji:
1. Skema tabel SQLite (dynamic_preferences, unresolved_tensions, subconscious_thoughts)
2. Fungsi Database Preferences, Tensions, & Subconscious
3. Mekanisme Dynamic Taste Formation (learn_preference_from_text)
4. Monolog Batin / Inner Monologue (generate_subconscious_thought)
5. Penyuntikan Sistem Prompt dengan Memori Selera & Curhat Balik
6. Sanitasi Teks Visual (#speech-bubble) vs Retensi Fish Audio (#clean_for_tts)
"""
import os
import sys
import time
import unittest

# Pastikan path modul terbaca
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.config import (
    SYSTEM_PROMPT,
    FISH_TEMPERATURE,
    FISH_TOP_P,
    FISH_REPETITION_PENALTY,
    TTS_SPEED,
)
from modules.db import (
    init_databases,
    record_dynamic_preference,
    get_top_preferences,
    add_unresolved_tension,
    get_pending_tensions,
    resolve_tension,
    save_subconscious_thought,
    get_recent_subconscious_thoughts,
)
from modules.memory import (
    build_system_prompt_with_memory,
    learn_preference_from_text,
    extract_open_domain_topic,
    bootstrap_historical_memories,
    record_tension_event,
    mark_tension_resolved,
    generate_subconscious_thought,
)
from modules.cleaner import clean_for_display, clean_for_tts, extract_motion_tag, prepare_voice_text, VALID_MOTION_TAGS
from modules.tts import compute_prosody_speed


class TestConsciousnessSystem(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # Inisialisasi struktur database
        init_databases()

    def test_01_persona_system_prompt_boundaries(self):
        """Memastikan persona memuat aturan otonomi, vocal quirks, healthy boundaries, dan larangan kata 'bestie'."""
        self.assertIn("sahabat karib perempuan", SYSTEM_PROMPT)
        self.assertIn("Larangan Penggunaan Kata 'Bestie'", SYSTEM_PROMPT)
        self.assertIn("Otonomi & Cara Menolak", SYSTEM_PROMPT)
        self.assertIn("Dynamic Evolving Preference", SYSTEM_PROMPT)
        self.assertIn("Emotional Vulnerability", SYSTEM_PROMPT)
        self.assertIn("Kebiasaan Verbal Manusiawi", SYSTEM_PROMPT)
        self.assertIn("Hhhmmph", SYSTEM_PROMPT)
        self.assertIn("Ihh", SYSTEM_PROMPT)

    def test_02_dynamic_preferences_crud(self):
        """Memastikan fungsi preferensi dinamis di SQLite berfungsi normal."""
        import time
        unique_item = f"GameTest_{int(time.time() * 1000)}"
        res = record_dynamic_preference(category="game", item=unique_item, affinity_delta=1.5, opinion="Suka banget musik fontaine")
        self.assertIsNotNone(res)
        self.assertEqual(res.get("category"), "game")
        self.assertEqual(res.get("item"), unique_item)
        self.assertEqual(res.get("interaction_count"), 1)

        # Cek update akumulatif
        res2 = record_dynamic_preference(category="game", item=unique_item, affinity_delta=1.0)
        self.assertGreater(res2.get("affinity_score", 0), 1.5)
        self.assertEqual(res2.get("interaction_count", 0), 2)

        # Ambil preferensi (limit besar agar tidak bergantung pada jumlah data historis)
        top = get_top_preferences(category="game", limit=10000)
        self.assertTrue(any(p["item"] == unique_item for p in top))

        # Bersihkan data uji agar tidak menumpuk di database pengguna.
        from modules.db import get_chat_db
        with get_chat_db() as con:
            con.execute("DELETE FROM dynamic_preferences WHERE item = ?", (unique_item,))
            con.commit()

    def test_03_learn_preference_from_text(self):
        """Memastikan sistem menyerap preferensi secara terbuka (open-domain) tanpa kata kunci hardcoded."""
        # Tes Game Bebas (misal game indie baru)
        pref_game = learn_preference_from_text("Tadi aku asyik banget main game simulator koloni antariksa")
        self.assertIsNotNone(pref_game)
        self.assertEqual(pref_game.get("category"), "game")
        self.assertIn("Simulator Koloni", pref_game.get("item"))

        # Tes Musik Bebas (misal instrumen daerah/jazz)
        pref_music = learn_preference_from_text("Lagi dengerin alunan seruling bambu santai nih")
        self.assertIsNotNone(pref_music)
        self.assertEqual(pref_music.get("category"), "musik")

        # Tes Aktivitas Koding/Teknis Bebas
        pref_tech = learn_preference_from_text("Lagi belajar arsitektur microservices buat kerjaan")
        self.assertIsNotNone(pref_tech)
        self.assertEqual(pref_tech.get("category"), "aktivitas")

    def test_04_unresolved_tension_cycle(self):
        """Memastikan siklus hal yang mengganjal di hati (Curhat Balik) berjalan penuh."""
        # Catat unek-unek
        tension_id = record_tension_event(
            topic="Kalah main game",
            feeling="worried",
            thought="Pengguna kelihatan kesel banget pas kalah match tadi, aku takut salah bicara.",
            session_id="test_session"
        )
        self.assertGreater(tension_id, 0)

        # Ambil pending tension
        pending = get_pending_tensions(session_id="test_session", limit=5)
        self.assertTrue(any(t["id"] == tension_id for t in pending))

        # Selesaikan tension
        resolved = mark_tension_resolved(tension_id)
        self.assertTrue(resolved)

        # Verifikasi tidak ada lagi di pending
        pending_after = get_pending_tensions(session_id="test_session", limit=5)
        self.assertFalse(any(t["id"] == tension_id for t in pending_after))

    def test_05_subconscious_thought_generation(self):
        """Memastikan monolog batin bawah sadar menghasilkan teks dan tercatat ke database."""
        thought = generate_subconscious_thought(session_id="test_session")
        self.assertTrue(len(thought) > 10)

        # Verifikasi tersimpan di riwayat subconscious_thoughts
        recent = get_recent_subconscious_thoughts(session_id="test_session", limit=3)
        self.assertTrue(len(recent) > 0)
        self.assertTrue(any(r["thought"] == thought for r in recent))

    def test_06_system_prompt_memory_injection(self):
        """Memastikan prompt yang disuntikkan memuat topik progresif organik dan hal mengganjal."""
        # Tambahkan preferensi dan tension aktif
        record_dynamic_preference("topik", "Belajar Koding Python", affinity_delta=2.0, opinion="Mooie senang nemenin ngoding")
        t_id = add_unresolved_tension("Unek-unek tes", "curious", "Penasaran apakah besok jadi jalan")

        injected = build_system_prompt_with_memory(SYSTEM_PROMPT, user_query="Gimana koding hari ini?")
        self.assertIn("--- Topik & Memori Percakapan yang Telah Dibahas Bersama Pengguna ---", injected)
        self.assertIn("--- Hal yang Saat Ini Sedang Mengganjal di Pikiranmu (Curhat Balik) ---", injected)
        self.assertIn("Penasaran apakah besok jadi jalan", injected)
        self.assertIn("[Level", injected)

        # Cleanup test tension
        resolve_tension(t_id)

    def test_07_visual_speech_bubble_cleaning(self):
        """Memastikan balon teks visual (#speech-bubble) bersih dari kode teknis vokal/motion."""
        raw_ai_reply = (
            "[motion: pout] (disapproving) Ihh, [sighing] nggak mau ah! "
            "[pause] Masa disuruh begadang? (soft tone) [chuckling] Tidur sana dulu~"
        )
        _, motion_tag = extract_motion_tag(raw_ai_reply)
        self.assertEqual(motion_tag, "pout")

        clean_visual = clean_for_display(raw_ai_reply)
        # Visual balon tidak boleh ada tag motion ataupun tag Fish Audio kurung siku / kurung bulat
        self.assertNotIn("[motion:", clean_visual)
        self.assertNotIn("[sighing]", clean_visual)
        self.assertNotIn("(disapproving)", clean_visual)
        self.assertNotIn("(soft tone)", clean_visual)
        self.assertNotIn("[chuckling]", clean_visual)
        self.assertIn("Ihh, nggak mau ah!", clean_visual)
        self.assertIn("Tidur sana dulu~", clean_visual)

    def test_08_fish_audio_tts_tag_preservation(self):
        """Memastikan pembersih TTS mempertahankan tag resmi Fish Audio untuk ekspresi vokal."""
        raw_text = (
            "[motion: thinking] (curious) Hmm... [pause] kalau menurut sudut pandangku sih, "
            "[sighing] mending coba opsi yang ini deh! [chuckling]"
        )
        tts_text = clean_for_tts(raw_text)
        # TTS HARUS menghapus motion avatar
        self.assertNotIn("[motion:", tts_text)
        # TTS HARUS mempertahankan tag Fish Audio (baik kurung bulat maupun kurung siku)
        self.assertIn("(curious)", tts_text)
        self.assertIn("[pause]", tts_text)
        self.assertIn("[sighing]", tts_text)
        self.assertIn("[chuckling]", tts_text)

    def test_11_fish_audio_bracket_multi_expressions(self):
        """Memastikan sistem mendukung multi-ekspresi hingga 5-6 tag resmi Fish Audio dalam format kurung siku [...]."""
        from modules.expressions import detect_expression, detect_all_expressions

        # Kalimat kompleks dengan 6 variasi tag ekspresi & nada vokal resmi Fish Audio
        sample = (
            "[motion: playful] [happy] Halo! [pause] [curious] Kamu lagi main apa? "
            "[soft tone] Boleh aku temenin? [laughing] [delighted] Pasti seru banget! [surprised] Eh ada boss!"
        )

        # 1. Verifikasi Motion Avatar terdeteksi dengan tepat
        _, motion_tag = extract_motion_tag(sample)
        self.assertEqual(motion_tag, "playful")

        # 2. Verifikasi Sanitasi Teks Visual (#speech-bubble)
        clean_visual = clean_for_display(sample)
        self.assertNotIn("[motion:", clean_visual)
        self.assertNotIn("[happy]", clean_visual)
        self.assertNotIn("[pause]", clean_visual)
        self.assertNotIn("[curious]", clean_visual)
        self.assertNotIn("[soft tone]", clean_visual)
        self.assertNotIn("[laughing]", clean_visual)
        self.assertNotIn("[delighted]", clean_visual)
        self.assertNotIn("[surprised]", clean_visual)
        self.assertIn("Halo! Kamu lagi main apa? Boleh aku temenin? Pasti seru banget! Eh ada boss!", clean_visual)

        # 3. Verifikasi Retensi Teks untuk TTS Fish Audio
        tts_text = clean_for_tts(sample)
        self.assertNotIn("[motion:", tts_text)
        self.assertIn("[happy]", tts_text)
        self.assertIn("[pause]", tts_text)
        self.assertIn("[curious]", tts_text)
        self.assertIn("[soft tone]", tts_text)
        self.assertIn("[laughing]", tts_text)
        self.assertIn("[delighted]", tts_text)
        self.assertIn("[surprised]", tts_text)

        # 4. Verifikasi Deteksi Ekspresi Utama (Primary Expression)
        primary_expr = detect_expression(sample)
        self.assertEqual(primary_expr, "happy")

        # 5. Verifikasi Multi-Ekspresi Runtun (6 ekspresi berurutan)
        all_exprs = detect_all_expressions(sample)
        self.assertGreaterEqual(len(all_exprs), 6)
        detected_tags = [e["tag"] for e in all_exprs]
        self.assertIn("[happy]", detected_tags)
        self.assertIn("[curious]", detected_tags)
        self.assertIn("[soft tone]", detected_tags)
        self.assertIn("[laughing]", detected_tags)
        self.assertIn("[delighted]", detected_tags)
        self.assertIn("[surprised]", detected_tags)

        # 6. Tes Kasus Multi-Ekspresi Kedua: Ngambek & Protes Imut (Pout / Upset / Hesitating / Breathless / Sad)
        sample_pout = (
            "[motion: pout] [upset] Ihh, [sighing] nggak mau ah! [nervous] Jangan aneh-aneh deh... "
            "[in a hurry tone] masa disuruh nemenin begadang? [sad] Aku ngantuk tau!"
        )
        tts_pout = clean_for_tts(sample_pout)
        self.assertNotIn("[motion:", tts_pout)
        self.assertIn("[upset]", tts_pout)
        self.assertIn("[sighing]", tts_pout)
        self.assertIn("[nervous]", tts_pout)
        self.assertIn("[in a hurry tone]", tts_pout)
        self.assertIn("[sad]", tts_pout)

        visual_pout = clean_for_display(sample_pout)
        self.assertNotIn("[upset]", visual_pout)
        self.assertNotIn("[sighing]", visual_pout)
        self.assertNotIn("[nervous]", visual_pout)
        self.assertNotIn("[in a hurry tone]", visual_pout)
        self.assertNotIn("[sad]", visual_pout)
        self.assertEqual(detect_expression(sample_pout), "angry")

    def test_09_historical_bootstrap(self):
        """Memastikan fungsi bootstrap memori historis membaca riwayat masa lalu tanpa error."""
        # Jalankan bootstrap paksa untuk memverifikasi proses membaca masa lalu
        bootstrap_historical_memories(force=True)
        # Verifikasi bahwa top preferences memuat topik-topik nyata
        top = get_top_preferences(limit=10)
        self.assertTrue(len(top) > 0)
        for t in top:
            self.assertIn("depth_level", t)
            self.assertGreaterEqual(t["depth_level"], 1)

    def test_10_open_domain_varieties(self):
        """Memastikan fungsi ekstraksi topik dapat mengenali berbagai topik terbuka non-game/non-populer."""
        samples = [
            ("Lagi mau ngulik mesin motor 2 tak nih", "aktivitas"),
            ("Suka baca buku filsafat stoikisme", "aktivitas"),
            ("Enak banget makan ramen pedas kuah kental", "makanan"),
            ("Gimana pendapatmu soal arsitektur kubernetes", "topik"),
        ]
        for sentence, expected_cat in samples:
            res = extract_open_domain_topic(sentence)
            self.assertIsNotNone(res, f"Gagal mengekstrak dari kalimat: {sentence}")
            cat, item, op = res
            self.assertEqual(cat, expected_cat)
            self.assertTrue(len(item) >= 3)

    def test_12_cross_platform_fish_audio_parity(self):
        """Memastikan paritas dan konsistensi tag Fish Audio kurung siku [...]
        berjalan seragam di ketiga platform: Web/Desktop Pet, GameWatcher, dan Discord Bot.
        """
        from modules.expressions import detect_expression, detect_all_expressions
        from modules.cleaner import prepare_voice_text, clean_for_display, extract_motion_tag

        # 1. Pipeline Web & Desktop Pet
        web_raw = (
            "[motion: thinking] [curious] Hmm... [pause] kalau menurut sudut pandangku sih, "
            "[soft tone] mending kita coba opsi yang ini. [confident] [happy] Pasti berhasil!"
        )
        _, web_motion = extract_motion_tag(web_raw)
        web_clean_display = clean_for_display(web_raw)
        web_expression = detect_expression(web_raw)  # Sekarang membaca langsung web_raw
        web_all_exprs = detect_all_expressions(web_raw)

        self.assertEqual(web_motion, "thinking")
        self.assertEqual(web_expression, "relaxed")  # [curious] maps to relaxed
        self.assertNotIn("[curious]", web_clean_display)
        self.assertNotIn("[pause]", web_clean_display)
        self.assertNotIn("[soft tone]", web_clean_display)
        self.assertNotIn("[confident]", web_clean_display)
        self.assertNotIn("[happy]", web_clean_display)
        self.assertGreaterEqual(len(web_all_exprs), 4)

        # 2. Pipeline GameWatcher (Realtime chunk)
        gw_raw = (
            "[motion: playful] [happy] Hehe, [chuckling] seru banget gameplay tadi! "
            "[pause] [delighted] Kamu jago banget! [confident] Pasti bisa tembus rank!"
        )
        _, gw_motion = extract_motion_tag(gw_raw)
        gw_clean_display = clean_for_display(gw_raw)
        gw_voice = prepare_voice_text(gw_raw, motion_tag=gw_motion)
        gw_expression = detect_expression(gw_raw)

        self.assertEqual(gw_expression, "happy")
        self.assertNotIn("[happy]", gw_clean_display)
        self.assertNotIn("[motion:", gw_clean_display)
        self.assertIn("[happy]", gw_voice)
        self.assertIn("[chuckling]", gw_voice)
        self.assertIn("[pause]", gw_voice)
        self.assertIn("[delighted]", gw_voice)
        self.assertIn("[confident]", gw_voice)

        # 3. Pipeline Discord Bot (Voice Channel + Chat Message)
        dc_raw = (
            "[motion: wave] [delighted] Halo semuanya! [pause] [excited] Senang banget bisa ngobrol di voice channel! "
            "[laughing] [happy] Hari ini kita mau bahas apa nih?"
        )
        clean_dc_reply, dc_motion = extract_motion_tag(dc_raw)
        dc_expression = detect_expression(dc_raw)
        dc_voice_text = prepare_voice_text(clean_dc_reply, motion_tag=dc_motion)
        dc_display_text = clean_for_display(dc_raw)

        # Audio Discord harus mempertahankan seluruh tag vokal kurung siku
        self.assertIn("[delighted]", dc_voice_text)
        self.assertIn("[pause]", dc_voice_text)
        self.assertIn("[excited]", dc_voice_text)
        self.assertIn("[laughing]", dc_voice_text)
        self.assertIn("[happy]", dc_voice_text)

        # Pesan teks Discord harus bersih total dari tag teknis kurung siku/gerakan
        self.assertNotIn("[motion:", dc_display_text)
        self.assertNotIn("[delighted]", dc_display_text)
        self.assertNotIn("[pause]", dc_display_text)
        self.assertNotIn("[excited]", dc_display_text)
        self.assertNotIn("[laughing]", dc_display_text)
        self.assertNotIn("[happy]", dc_display_text)
        self.assertIn("Halo semuanya! Senang banget bisa ngobrol di voice channel!", dc_display_text)

        # Emoji mapping Discord bot
        expr_emoji = {"happy": "✨", "relaxed": "🌸", "surprised": "😲", "sad": "🥺", "angry": "😤"}.get(dc_expression, "🌸")
        self.assertEqual(expr_emoji, "✨")  # [delighted] maps to happy -> ✨

    def test_13_discord_vs_pc_persona_isolation(self):
        """Memastikan kepribadian, memori intim, dan curhat balik pengguna PC
        TERISOLASI TOTAL dan TIDAK BERCAMPUR dengan pengguna/server Discord bot.
        """
        # 1. Tambahkan data tension personal untuk pengguna PC
        t_id = add_unresolved_tension(
            topic="Kelelahan lembur ngoding",
            feeling="worried",
            thought="Pengguna kelihatan lelah banget tadi malam, aku khawatir dia sakit.",
            session_id="web_default"
        )

        # 2. Prompt untuk Pengguna Utama PC (Web / Desktop Pet / GameWatcher)
        pc_prompt = build_system_prompt_with_memory(
            SYSTEM_PROMPT,
            user_query="Halo Mooie",
            platform="web",
            session_id="web_default"
        )
        self.assertIn("Tingkat kedekatanmu dengan pengguna: Level", pc_prompt)
        self.assertIn("--- Hal yang Saat Ini Sedang Mengganjal di Pikiranmu (Curhat Balik) ---", pc_prompt)
        self.assertIn("Kelelahan lembur ngoding", pc_prompt)
        self.assertIn("Topik & Memori Percakapan yang Telah Dibahas Bersama Pengguna", pc_prompt)

        # 3. Prompt untuk Discord Bot (Komunitas Publik)
        discord_prompt = build_system_prompt_with_memory(
            SYSTEM_PROMPT,
            user_query="Halo Mooie",
            platform="discord",
            session_id="discord_room_99"
        )
        # Harus memuat panduan etika privasi Discord
        self.assertIn("--- Konteks Platform Discord (Server / Voice Channel) ---", discord_prompt)
        self.assertIn("JAGA PRIVASI PENGGUNA UTAMA", discord_prompt)

        # DILARANG MEMUAT data intim pengguna PC di Discord:
        self.assertNotIn("Tingkat kedekatanmu dengan pengguna: Level", discord_prompt)
        self.assertNotIn("--- Hal yang Saat Ini Sedang Mengganjal di Pikiranmu (Curhat Balik) ---", discord_prompt)
        self.assertNotIn("Kelelahan lembur ngoding", discord_prompt)
        self.assertNotIn("Topik & Memori Percakapan yang Telah Dibahas Bersama Pengguna", discord_prompt)

        # Cleanup test tension
        resolve_tension(t_id)

    def test_14_anti_spam_hehe_and_docx_offer(self):
        """Memastikan filter pembersih secara efektif menghapus kata 'hehe' (dan variasinya)
        serta membuang kalimat penawaran dokumen Word (.docx) secara menyeluruh.
        """
        raw_text_1 = (
            "[motion: playful] [happy] Hehe, halo semuanya! Senang bisa ngobrol lagi. "
            "Ini rangkuman dokumen penting yang kamu minta tadi.\n\n"
            "*(Kalau kamu butuh rangkuman ini dalam bentuk berkas Word (.docx), bilang ya, nanti aku buatkan!)*"
        )

        display_1 = clean_for_display(raw_text_1)
        voice_1 = clean_for_tts(raw_text_1)

        # 1. Pastikan penawaran Word (.docx) 100% dibuang dari tampilan & suara
        self.assertNotIn("Kalau kamu butuh rangkuman ini dalam bentuk berkas Word", display_1)
        self.assertNotIn("Kalau kamu butuh rangkuman ini dalam bentuk berkas Word", voice_1)
        self.assertNotIn(".docx", display_1)
        self.assertNotIn(".docx", voice_1)

        # 2. Pastikan kata tawa 'hehe' dan variasinya hilang dari teks tampilan
        self.assertNotIn("Hehe", display_1)
        self.assertNotIn("hehe", display_1)
        self.assertTrue(display_1.startswith("Halo semuanya!"))

        # 3. Pastikan kata tawa 'hehe' hilang dari suara TTS namun tag vokal emosi tetap dipertahankan
        self.assertNotIn("Hehe", voice_1)
        self.assertNotIn("hehe", voice_1)
        self.assertIn("[happy]", voice_1)

        # 4. Berbagai variasi kata hehe di berbagai posisi teks
        samples = [
            ("Hehe, halo semuanya!", "Halo semuanya!"),
            ("-hehe, seru banget!", "Seru banget!"),
            ("Main game seru banget hehe~", "Main game seru banget"),
            ("Aku tertawa hehehe... besok main lagi ya!", "Aku tertawa... Besok main lagi ya!"),
        ]
        for inp, exp in samples:
            res = clean_for_display(inp)
            self.assertEqual(res, exp)
            self.assertNotIn("hehe", res.lower())

        # 5. Untagged text dengan 'hehe' mendapatkan emosi [chuckling] tanpa mengucapkan kata 'hehe'
        untagged_sample = "Hehe, lucu banget ceritamu tadi!"
        prepared_voice = prepare_voice_text(untagged_sample, motion_tag="talk")
        self.assertTrue(prepared_voice.startswith("[chuckling]"))
        self.assertNotIn("hehe", prepared_voice.lower())
        self.assertIn("Lucu banget ceritamu tadi!", prepared_voice)

    def test_15_fish_audio_prosody_and_reduplication_parity(self):
        """Memastikan kata ulang Bahasa Indonesia terlindungi (tidak patah-patah menjadi koma),
        tanda baca ellipsis dirapikan, parameter Fish Audio terpusat, dan fallback emosi lebih ceria.
        """
        # 1. Perlindungan kata ulang Bahasa Indonesia dari pemenggalan koma
        id_reduplication_text = "Halo teman-teman! Kita jalan-jalan santai, pelan-pelan ya. Hati-hati di jalan!"
        cleaned_tts = clean_for_tts(id_reduplication_text)
        self.assertIn("teman-teman", cleaned_tts)
        self.assertIn("jalan-jalan", cleaned_tts)
        self.assertIn("pelan-pelan", cleaned_tts)
        self.assertIn("Hati-hati", cleaned_tts)
        self.assertNotIn("teman, teman", cleaned_tts)
        self.assertNotIn("jalan, jalan", cleaned_tts)
        self.assertNotIn("pelan, pelan", cleaned_tts)

        # 2. Titik dua dan pemisah klausa dash menjadi jeda koma, sementara kata ulang tetap utuh
        clause_text = "Ingat ya: jangan buru-buru -- santai saja!"
        cleaned_clause = clean_for_tts(clause_text)
        self.assertIn("buru-buru", cleaned_clause)
        self.assertNotIn("buru, buru", cleaned_clause)
        self.assertIn("Ingat ya, jangan buru-buru, santai saja!", cleaned_clause)

        # 3. Ellipsis (...) dirapikan agar tidak memicu jeda hening janggal
        ellipsis_text = "Hmm... sebentar ya... coba aku cek dulu."
        cleaned_ellipsis = clean_for_tts(ellipsis_text)
        self.assertNotIn("...", cleaned_ellipsis)
        self.assertIn("Hmm, sebentar ya, coba aku cek dulu.", cleaned_ellipsis)

        # 4. Pemetaan emosi default 'talk' menjadi [cheerful] (siang) atau [soft tone] (larut malam 23:00-05:00)
        voice_talk = prepare_voice_text("Halo semuanya! Senang bisa ngobrol.", motion_tag="talk")
        now_h = time.localtime().tm_hour
        expected_tag = "[soft tone]" if (now_h >= 23 or now_h < 5) else "[cheerful]"
        self.assertTrue(voice_talk.startswith(expected_tag))

        # 5. Verifikasi transisi emosi dinamis bertahap (Dynamic Emotional Transition):
        # Nada marah/ngambek (pout -> [upset]) TIDAK langsung menempel di kata pembuka 'Halo!'
        voice_pout = prepare_voice_text("Halo! Kenapa sih kamu cuekin aku dari tadi?", motion_tag="pout")
        self.assertFalse(voice_pout.startswith("[upset]"))
        self.assertTrue(voice_pout.startswith("Halo!"))
        self.assertIn("[pause] [upset]", voice_pout)

        # 6. Verifikasi privasi nama pengguna:
        # Jika ALLOW_USER_NAME_MENTION False, nama dari konfigurasi (.env) atau 'User' disaring menjadi 'kamu'
        import modules.cleaner as _cleaner_mod
        orig_names = _cleaner_mod.USER_FILTER_NAMES
        orig_user = _cleaner_mod.USER_NAME
        try:
            _cleaner_mod.USER_FILTER_NAMES = ["Budi Santoso", "Budi"]
            _cleaner_mod.USER_NAME = "Budi Santoso"
            name_sample = "Halo Budi, kamu lagi apa? Budi Santoso mau temenin aku main game nggak?"
            clean_name_vis = clean_for_display(name_sample)
            self.assertNotIn("Budi", clean_name_vis)
            self.assertIn("Halo, kamu lagi apa?", clean_name_vis)
            self.assertIn("kamu mau temenin aku", clean_name_vis)

            clean_name_tts = clean_for_tts(name_sample)
            self.assertNotIn("Budi", clean_name_tts)
        finally:
            _cleaner_mod.USER_FILTER_NAMES = orig_names
            _cleaner_mod.USER_NAME = orig_user

        # 7. Verifikasi parameter akustik alami & terpusat dari .env / config
        self.assertGreaterEqual(FISH_TEMPERATURE, 0.60)
        self.assertLessEqual(FISH_TEMPERATURE, 0.75)
        self.assertEqual(FISH_TEMPERATURE, 0.68)
        self.assertGreaterEqual(FISH_TOP_P, 0.85)
        self.assertLessEqual(FISH_TOP_P, 0.95)
        self.assertEqual(FISH_TOP_P, 0.90)
        self.assertLessEqual(FISH_REPETITION_PENALTY, 1.05)
        self.assertEqual(FISH_REPETITION_PENALTY, 1.02)
        self.assertGreaterEqual(TTS_SPEED, 0.90)
        self.assertLessEqual(TTS_SPEED, 1.10)
        now_h = time.localtime().tm_hour
        night = now_h >= 23 or now_h < 5
        expected_speed = round(max(0.90, TTS_SPEED - 0.04), 2) if night else TTS_SPEED
        self.assertEqual(compute_prosody_speed("talk"), expected_speed)

    def test_12_motion_tags_emosi_baru(self):
        """Tag sad/angry/hide_face harus terurai, baik mentah maupun alias Indonesia."""
        cases = {
            "[motion: sad] Aku ikut sedih...": "sad",
            "[motion: sedih] Yah...": "sad",
            "[motion: angry] Ihh kesel!": "angry",
            "[motion: marah] Hmph!": "angry",
            "[motion: hide_face] Aku malu banget...": "hide_face",
            "[motion: tutup_muka] Jangan lihat!": "hide_face",
        }
        for raw, expected in cases.items():
            clean, tag = extract_motion_tag(raw)
            self.assertEqual(tag, expected, msg=raw)
            self.assertNotIn("[motion:", clean)
            self.assertIn(expected, VALID_MOTION_TAGS)


if __name__ == "__main__":
    unittest.main()
