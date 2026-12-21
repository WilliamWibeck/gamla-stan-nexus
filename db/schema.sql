-- Gamla Stan Nexus: historical sources, their HTR/OCR text and the records extracted from it.
-- Postgres (Neon). Applied by: python tools/db_load.py schema
-- Scans are not stored: each scan keeps its archive's IIIF image service address. Line boxes are in pixels of
-- the image as downloaded (image_width x image_height); fetch the same size with
--   {iiif_service}/full/{image_width},/0/default.jpg

create extension if not exists pg_trgm;

-- One volume or newspaper run: a court protocol volume, or one paper's year.
create table if not exists sources (
    id            serial primary key,
    key           text not null unique,          -- stable handle, e.g. 'svea-hovratt-AId11', 'dagligt-allehanda-1792'
    kind          text not null check (kind in ('newspaper', 'court_protocol')),
    title         text not null,
    institution   text not null,                 -- 'Kungliga biblioteket', 'Riksarkivet'
    archive_ref   text,                          -- e.g. 'SE/RA/420422/01/A I d/11', KB bib id
    manifest_url  text,                          -- IIIF manifest when the volume has one
    year_from     int,
    year_to       int,
    notes         text,
    loaded_at     timestamptz not null default now()
);

-- One scanned image (a newspaper page, or a two-page spread of a protocol).
create table if not exists scans (
    id            serial primary key,
    source_id     int not null references sources (id) on delete cascade,
    seq           int not null,                  -- order within the source
    file_name     text not null,                 -- name used by the pipeline, e.g. R0002231_0006.jpg
    iiif_service  text,                          -- archive's IIIF image service (null if unknown)
    viewer_url    text,                          -- archive's own page viewer, for people
    image_width   int,                           -- size of the image the boxes refer to
    image_height  int,
    issue_date    date,                          -- newspapers: issue date
    page          int,                           -- newspapers: page in the issue
    htr_models    jsonb,                         -- models that read this scan
    unique (source_id, seq),
    unique (source_id, file_name)
);

-- Every recognised line, in reading order.
create table if not exists lines (
    id            bigserial primary key,
    source_id     int not null references sources (id) on delete cascade,
    scan_id       int not null references scans (id) on delete cascade,
    seq           int not null,                  -- reading order within the source (court: line number in the volume)
    side          text,                          -- 'left' / 'right' on a spread
    kind          text not null default 'text',  -- text, header, page_no, catchword, separator, masthead, ...
    text          text not null,
    conf          real,
    bbox          int[],                         -- x0, y0, x1, y1
    page_no       int,                           -- printed/written page number
    session_date  date,                          -- court: court day the line belongs to
    unique (source_id, seq)
);
create index if not exists lines_scan on lines (scan_id);
create index if not exists lines_text_trgm on lines using gin (text gin_trgm_ops);

-- A newspaper notice or a court protocol entry: a run of lines plus extracted facts.
create table if not exists records (
    id                text primary key,
    source_id         int not null references sources (id) on delete cascade,
    record_type       text not null,             -- 'Newspaper Notice', 'Court Protocol'
    first_seq         int not null,              -- lines.seq range in the same source
    last_seq          int not null,
    label             text,
    description       text,
    date              date,
    category          text,
    entry_kind        text,                      -- court: förhör, vittnesmål, beslut, ...
    address           text,
    lat               double precision,
    lng               double precision,
    location_where    text,                      -- gamla_stan / elsewhere / unknown
    original_spelling text,
    ocr_conf          real,
    llm_model         text,
    metadata          jsonb not null default '{}'
);
create index if not exists records_source on records (source_id, first_seq);
create index if not exists records_date on records (date);
create index if not exists records_text_trgm on records using gin (original_spelling gin_trgm_ops);

create table if not exists record_people (
    record_id  text not null references records (id) on delete cascade,
    name       text not null,
    role       text
);
create index if not exists record_people_name on record_people using gin (name gin_trgm_ops);
create index if not exists record_people_record on record_people (record_id);

create table if not exists record_locations (
    record_id  text not null references records (id) on delete cascade,
    name       text not null
);
create index if not exists record_locations_name on record_locations using gin (name gin_trgm_ops);
create index if not exists record_locations_record on record_locations (record_id);

-- The place register (tools/places_register.json): one row per historical place.
create table if not exists places (
    id         text primary key,                 -- stable slug, e.g. 'stora-nygatan'
    name       text not null,
    type       text,                             -- street, square, bridge, church, building, institution, district, ...
    district   text,
    lat        double precision,
    lng        double precision,
    aliases    text[] not null default '{}',
    note       text
);

-- Which places a record names, and how (tools/build_places.py).
-- role: 'event' (where something happened), 'reply' (where to report/claim/ask),
--       'mentioned' (anything else). Reload with `db_load.py places` after loading sources.
create table if not exists record_places (
    record_id  text not null references records (id) on delete cascade,
    place_id   text not null references places (id) on delete cascade,
    role       text not null,
    house_no   int,
    quote      text
);
create index if not exists record_places_place on record_places (place_id, role);
create index if not exists record_places_record on record_places (record_id);
