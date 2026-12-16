//! A fixed palette and an eight-step melody. Only declarative synthetic input
//! is accepted. File bytes are stored in the save, never reconstructed from
//! URLs, arbitrary paths, resident portraits, or private files on the host.
use super::{File, Item, Reason};

pub(super) fn encode(item: &Item) -> Result<Option<File>, Reason> {
    match item {
        Item::Description { .. } => Ok(None),
        Item::Drawing { pixels } => {
            if pixels.len() != 12 * 8
                || !pixels.bytes().all(|p| (b'0'..=b'5').contains(&p))
                || pixels.bytes().all(|p| p == b'0')
            {
                return Err(Reason::Invalid);
            }
            // Windows BMP, 24-bit BGR, 12 x 8. 36 bytes per row, no padding.
            let mut b = b"BM".to_vec();
            for v in [
                342u32,
                0,
                54,
                40,
                12,
                8,
                0x0018_0001,
                0,
                288,
                2835,
                2835,
                0,
                0,
            ] {
                b.extend(v.to_le_bytes());
            }
            let palette = [
                [20, 27, 35],
                [246, 148, 44],
                [252, 224, 162],
                [124, 192, 201],
                [74, 100, 144],
                [221, 87, 90],
            ];
            for row in pixels.as_bytes().chunks_exact(12).rev() {
                for p in row {
                    let [r, g, blue] = palette[usize::from(*p - b'0')];
                    b.extend([blue, g, r]);
                }
            }
            Ok(Some(File {
                mime: "image/bmp".into(),
                bytes: b,
            }))
        }
        Item::Melody { notes } => {
            if notes.len() != 8
                || !notes.bytes().all(|n| (b'0'..=b'7').contains(&n))
                || notes.bytes().all(|n| n == b'0')
            {
                return Err(Reason::Invalid);
            }
            // PCM mono, 8000 Hz, 8 bit. Integer triangle wave, tapered ends.
            let mut b = b"RIFF".to_vec();
            b.extend(8036u32.to_le_bytes());
            b.extend(b"WAVEfmt ");
            for v in [16u32, 0x0001_0001, 8000, 8000, 0x0008_0001] {
                b.extend(v.to_le_bytes());
            }
            b.extend(b"data");
            b.extend(8000u32.to_le_bytes());
            for n in notes.bytes() {
                let freq = [0i32, 262, 294, 330, 349, 392, 440, 494][usize::from(n - b'0')];
                for i in 0..1000 {
                    let phase = (i * freq % 8000 - 4000).abs();
                    let wave = if freq == 0 {
                        0
                    } else {
                        (phase - 2000) * i.min(999 - i).min(80) / 4000
                    };
                    b.push((128 + wave) as u8);
                }
            }
            Ok(Some(File {
                mime: "audio/wav".into(),
                bytes: b,
            }))
        }
    }
}
