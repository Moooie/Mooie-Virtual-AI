import { Field, INPUT_CLASS } from '../../components/ui/Field';
import { SectionCard } from '../../components/ui/SectionCard';
import { TagInput } from '../../components/ui/TagInput';
import { ToggleSwitch } from '../../components/ui/ToggleSwitch';
import type { AppStore } from '../../hooks/useAppStore';
import { parseBool } from '../../lib/envMeta';

interface IdentityIdlePageProps {
  store: AppStore;
}

export function IdentityIdlePage({ store }: IdentityIdlePageProps) {
  const userName = store.getValue('USER_NAME');
  const filterNames = store.getValue('USER_FILTER_NAMES');
  const allowMention = parseBool(store.getValue('ALLOW_USER_NAME_MENTION'), false);

  const idleEnabled = parseBool(store.getValue('ENABLE_SUBCONSCIOUS_IDLE'), true);
  const idleMinutes = store.getValue('SUBCONSCIOUS_IDLE_MINUTES');
  const maxBurst = store.getValue('SUBCONSCIOUS_MAX_BURST');

  return (
    <div className="space-y-6">
      <SectionCard
        title="Identitas & Privasi Nama Pengguna"
        description="Atur nama panggilan pengguna serta filter privasi saat siaran langsung (stream-safe)."
      >
        <div className="space-y-5">
          <Field
            label="Nama Pengguna Utama"
            envKey="USER_NAME"
            htmlFor="env-user-name"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'USER_NAME')}
            hint="Nama yang dikenal Mooie di konteks lokal. Kosongkan jika tidak ingin menyimpan nama pribadi."
          >
            <input
              id="env-user-name"
              type="text"
              value={userName}
              onChange={(e) => store.setField('USER_NAME', e.target.value)}
              placeholder="Contoh: Nama panggilan"
              className={INPUT_CLASS}
            />
          </Field>

          <Field
            label="Daftar Nama yang Disensor / Difilter"
            envKey="USER_FILTER_NAMES"
            htmlFor="env-user-filter"
            modified={Object.prototype.hasOwnProperty.call(store.draft, 'USER_FILTER_NAMES')}
            hint="Ketik nama lalu tekan Enter atau koma. Nama dalam daftar ini disaring saat penyebutan nama dimatikan."
          >
            <TagInput
              id="env-user-filter"
              value={filterNames}
              onChange={(csv) => store.setField('USER_FILTER_NAMES', csv)}
              placeholder="Tambah nama untuk difilter..."
            />
          </Field>

          <div className="border-t border-hairline pt-4">
            <ToggleSwitch
              id="env-allow-mention"
              checked={allowMention}
              onChange={(next) =>
                store.setField('ALLOW_USER_NAME_MENTION', next ? 'true' : 'false')
              }
              label="Izinkan Mooie Menyebut Nama Pengguna (ALLOW_USER_NAME_MENTION)"
              description="Matikan saat sedang live stream agar Mooie tidak mengucapkan nama asli secara tidak sengaja."
            />
          </div>
        </div>
      </SectionCard>

      <SectionCard
        title="Pikiran Bawah Sadar & Mode Idle"
        description="Mengatur seberapa sering Mooie memunculkan balon pikiran spontan saat suasana tenang."
      >
        <div className="space-y-5">
          <ToggleSwitch
            id="env-subconscious-idle"
            checked={idleEnabled}
            onChange={(next) =>
              store.setField('ENABLE_SUBCONSCIOUS_IDLE', next ? 'true' : 'false')
            }
            label="Aktifkan Subconscious Idle (ENABLE_SUBCONSCIOUS_IDLE)"
            description="Saat aktif, Mooie dapat menampilkan thought bubble ringan ketika lama tidak diajak berbicara."
          />

          <div className="grid grid-cols-1 gap-5 border-t border-hairline pt-4 md:grid-cols-2">
            <Field
              label="Jeda Idle Sebelum Pemicu (menit)"
              envKey="SUBCONSCIOUS_IDLE_MINUTES"
              htmlFor="env-idle-mins"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'SUBCONSCIOUS_IDLE_MINUTES',
              )}
              hint="Durasi hening minimal sebelum pikiran spontan muncul."
            >
              <input
                id="env-idle-mins"
                type="number"
                min={1}
                max={120}
                step={0.5}
                value={idleMinutes}
                onChange={(e) => store.setField('SUBCONSCIOUS_IDLE_MINUTES', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>

            <Field
              label="Maksimum Pemicu Beruntun"
              envKey="SUBCONSCIOUS_MAX_BURST"
              htmlFor="env-idle-burst"
              modified={Object.prototype.hasOwnProperty.call(
                store.draft,
                'SUBCONSCIOUS_MAX_BURST',
              )}
              hint="Batas jumlah pikiran spontan berturut-turut sebelum menunggu interaksi pengguna."
            >
              <input
                id="env-idle-burst"
                type="number"
                min={1}
                max={10}
                step={1}
                value={maxBurst}
                onChange={(e) => store.setField('SUBCONSCIOUS_MAX_BURST', e.target.value)}
                className={`${INPUT_CLASS} font-mono tabular-nums`}
              />
            </Field>
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
