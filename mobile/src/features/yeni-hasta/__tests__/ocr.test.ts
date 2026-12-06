import { ApiError } from '@/api/errors';
import { createReportUpload, readReport, restoreOcr, toFileUri } from '../ocr';

jest.mock('expo-file-system', () => ({
  File: class {
    name = 'report.jpg';
    type = 'image/jpeg';
    uri: string;
    constructor(uri: string) { this.uri = uri; }
    async bytes() { return new Uint8Array([255, 216, 255]); }
  },
}));

it('fotoğrafı Expo fetch tarafından okunabilen File olarak ekler', async () => {
  const append = jest.spyOn(FormData.prototype, 'append').mockImplementation(() => {});
  try {
    createReportUpload('file:///report.jpg');
    expect(append.mock.calls[0][0]).toBe('foto');
    const file = append.mock.calls[0][1] as unknown as { uri: string; name: string; bytes: () => Promise<Uint8Array> };
    expect(file.uri).toBe('file:///report.jpg');
    expect(file.name).toBe('report.jpg');
    expect(await file.bytes()).toEqual(new Uint8Array([255, 216, 255]));
  } finally {
    append.mockRestore();
  }
});

describe('readReport', () => {
  const noWait = async () => {};

  it('iş bitene kadar durumu sorar ve ilerlemeyi bildirir', async () => {
    const client = {
      upload: jest.fn(async () => ({ is_id: 'a1', durum: 'sirada', motor: 'qwen3.5:9b', sira: 1 })),
      get: jest.fn()
        .mockResolvedValueOnce({ is_id: 'a1', durum: 'okunuyor', motor: 'qwen3.5:9b', gecen_sn: 75 })
        .mockResolvedValueOnce({ is_id: 'a1', durum: 'bitti', motor: 'qwen3.5:9b', metin: 'Sertralin 50 mg' }),
      post: jest.fn(),
    };
    const progress: string[] = [];
    const result = await readReport(client as never, 'file:///r.jpg', (p) => progress.push(p), noWait);
    expect(result).toEqual({ metin: 'Sertralin 50 mg', motor: 'qwen3.5:9b', temizlenen: {} });
    expect(client.get).toHaveBeenCalledWith('/api/m/rapor/ocr/a1');
    expect(progress).toEqual(['Sırada: önünde 1 sayfa var…', 'Qwen okuyor… 1 dk 15 sn (bir sayfa birkaç dakika sürebilir)']);
  });

  it('tek ağ kesintisinde yeniden dener, sunucu hatasını gösterir', async () => {
    const client = {
      upload: jest.fn(async () => ({ is_id: 'a1', durum: 'okunuyor', motor: 'q' })),
      get: jest.fn()
        .mockRejectedValueOnce(new ApiError('ag', null, 'ağ yok'))
        .mockResolvedValueOnce({ is_id: 'a1', durum: 'hata', motor: 'q', hata: 'Qwen raporu okuyamadı.' }),
      post: jest.fn(),
    };
    await expect(readReport(client as never, 'file:///r.jpg', () => {}, noWait)).rejects.toThrow('Qwen raporu okuyamadı.');
    expect(client.get).toHaveBeenCalledTimes(2);
  });
});

it('öneksiz dosya yoluna file:// ekler', () => {
  expect(toFileUri('/private/var/tmp/a.jpg')).toBe('file:///private/var/tmp/a.jpg');
  expect(toFileUri('file:///a.jpg')).toBe('file:///a.jpg');
});

it('kırpma alanı form alanı olarak eklenir', () => {
  const append = jest.spyOn(FormData.prototype, 'append').mockImplementation(() => {});
  try {
    createReportUpload('file:///r.jpg', { x: 0, y: 0.1, w: 1, h: 0.5 });
    expect(append.mock.calls[1]).toEqual(['kirp', '{"x":0,"y":0.1,"w":1,"h":0.5}']);
  } finally {
    append.mockRestore();
  }
});

describe('restoreOcr', () => {
  it('okunmuş sayfaları bitti olarak geri yükler, okunamayanı eksik bırakır', () => {
    const out = restoreOcr(['a.jpg', 'b.jpg', 'c.jpg'], [{ metin: 'bir', motor: 'm' }, null, { metin: '', motor: 'm' }]);
    expect(out['a.jpg']).toEqual({ status: 'done', result: { metin: 'bir', motor: 'm' } });
    expect(out['b.jpg']).toBeUndefined();
    expect(out['c.jpg']?.result?.metin).toBe(''); // boş okuma da geçerli sonuçtur ("metin bulunamadı")
  });
  it('okuma bilgisi yoksa boş döner', () => {
    expect(restoreOcr(['a.jpg'])).toEqual({});
  });
});
