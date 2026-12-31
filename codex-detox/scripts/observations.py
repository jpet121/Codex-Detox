"""Retain complete observations in bounded immutable files and referenced receipts."""
import hashlib
import re
import uuid

from core import decode_record, LEGACY_RECEIPT_LIMIT, digest, guarded, now, object_fields, read_bytes, require_equal, save, publish_bytes


def observation_record(**fields):
    return dict(observations=[],observation_storage='files-v1',observation_head=None,observation_count=0,**fields)


def observation_payload(record, receipt, value):
    object_fields(value)
    history=guarded(receipt.parent/(receipt.stem+'-observations'))
    previous=record.get('observation_head')
    if previous is not None:
        require_equal(bool(re.fullmatch('[a-f0-9]{32}\\.json',previous)),True,'Invalid observation history pointer')
    number=record.get('observation_count',0)+1
    name=uuid.uuid4().hex+'.json'
    event={
        'format':'codex-detox-observation-v1',
        'receipt':receipt.name,
        'plan_hash':record.get('plan_hash'),
        'sequence':number,
        'previous':previous,
        'recorded_at':now(),
        'observation':value}
    summary={key:value[key] for key in ['assessment','causation','attempt','operation','matched'] if key in value}
    summary.update(event=str(history/name),recorded_at=event['recorded_at'],observation_sha256=digest(value))
    updates = dict(
        observation_storage='files-v1',
        observation_head=name,
        observation_count=number,
        observations=[summary])
    return history/name, event, updates


def store_observation(record, receipt, value):
    path, event, updates = observation_payload(record, receipt, value)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    save(path, event, overwrite=False)
    record.update(updates)


def migrate_observations(record, receipt):
    if record.get('observation_storage')=='files-v1':
        return
    raw=read_bytes(receipt,LEGACY_RECEIPT_LIMIT)
    require_equal(digest(decode_record(raw)),digest(record),'Receipt changed before migration; preserve both versions')
    previous=record.get('observations',[])
    require_equal(type(previous),list,'Legacy observation history must be a list')
    history=guarded(receipt.parent/(receipt.stem+'-observations'))
    history.mkdir(mode=0o700,exist_ok=True)
    identity=hashlib.sha256(raw).hexdigest()
    archive=history/('legacy-'+identity[:32]+'.json')
    if archive.exists():
        require_equal(read_bytes(archive,LEGACY_RECEIPT_LIMIT),raw,'Occupied legacy snapshot differs; preserve it')
    else:
        publish_bytes(archive, raw, prefix='.legacy-')
    record.update(observation_record(legacy_receipt_archive=str(archive),legacy_receipt_sha256=identity))
    for value in previous:
        store_observation(record,receipt,value)
    save(receipt,record)
