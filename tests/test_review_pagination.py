"""Review contact pages keep every clause frame legible without ffmpeg fixtures."""
from pathlib import Path

from PIL import Image

from real_video_agent import autopilot
from real_video_agent.download_support import write_json


def review_fixture(root, count, monkeypatch):
    out=root/'rendered';out.mkdir()
    movie=out/'one-minute-final.mp4';movie.write_bytes(b'test fixture, not encoded video')
    write_json(out/'timeline.json',dict(shots=[
        dict(clause=i,start=i*2.0,end=i*2.0+1.0,mode='narration' if i%2==0 else 'original')
        for i in range(count)]))
    def fake_run(args):
        index=int(Path(args[-1]).stem)
        Image.new('RGB',(48,27),(index,80,120)).save(args[-1])
    monkeypatch.setattr(autopilot,'run',fake_run)
    from real_video_agent import review_evidence
    monkeypatch.setattr(review_evidence,'motion_cut_review',lambda *args,**kwargs:{'passed':True})


def test_review_packet_pages_more_than_twelve_frames_without_dropping_any(tmp_path,monkeypatch):
    review_fixture(tmp_path,13,monkeypatch)

    result=autopilot.review_packet(tmp_path)

    assert result['contact_sheet'].replace('\\','/')=='rendered/review/contact.jpg'
    assert [path.replace('\\','/') for path in result['contact_sheets']]==[
        'rendered/review/contact-01.jpg','rendered/review/contact-02.jpg']
    review=tmp_path/'rendered/review'
    assert (review/'contact.jpg').is_file()
    assert all((tmp_path/path).is_file() for path in result['contact_sheets'])
    assert len(result['frames'])==13
    assert len(set(result['frames']))==13
    assert all((tmp_path/path).is_file() for path in result['frames'])
    with Image.open(review/'contact-01.jpg') as page:
        assert page.size==(1200,940)  # 12 frames, four rows.
    with Image.open(review/'contact-02.jpg') as page:
        assert page.size==(1200,235)  # The 13th frame appears on its own page.
    with Image.open(review/'contact.jpg') as legacy:
        assert legacy.size==(1200,1175)  # The legacy all-frame contact remains available.


def test_review_packet_keeps_exactly_twelve_frames_on_one_page(tmp_path,monkeypatch):
    review_fixture(tmp_path,12,monkeypatch)

    result=autopilot.review_packet(tmp_path)

    assert [path.replace('\\','/') for path in result['contact_sheets']]==['rendered/review/contact.jpg']
    assert len(result['frames'])==12
    assert len(set(result['frames']))==12
    assert all((tmp_path/path).is_file() for path in result['frames'])
    assert not (tmp_path/'rendered/review/contact-01.jpg').exists()
    with Image.open(tmp_path/'rendered/review/contact.jpg') as page:
        assert page.size==(1200,940)
