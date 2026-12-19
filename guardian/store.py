import chromadb


class Chunk:
    def __init__(self, id, doc_id, source, text):
        self.id = id
        self.doc_id = doc_id
        self.source = source
        self.text = text


# split text into chunks
def chunk_text(text):
    chunks = []
    current = ""
    for p in text.split("\n\n"):
        p = p.strip()
        if not p:
            continue
        if not current:
            current = p
        elif len(current) + len(p) + 2 > 900:
            chunks.append(current)
            current = p
        else:
            current = current + "\n\n" + p
    if current:
        chunks.append(current)
    return chunks


def to_chunks(ids, docs, metas):
    chunks = []
    for i, d, m in zip(ids, docs, metas):
        chunks.append(Chunk(i, m["doc_id"], m["source"], d))
    return chunks


class DocStore:
    def __init__(self):
        client = chromadb.EphemeralClient()
        self.collection = client.create_collection(
            "corpus", metadata={"hnsw:space": "cosine"}
        )

    def add_doc(self, doc_id, text, source):
        texts = chunk_text(text)
        ids = []
        metas = []
        for i in range(len(texts)):
            ids.append(doc_id + "#" + str(i))
            metas.append({"doc_id": doc_id, "source": source})
        self.collection.add(ids=ids, documents=texts, metadatas=metas)

    def remove_doc(self, doc_id):
        self.collection.delete(where={"doc_id": doc_id})

    def load_dir(self, directory):
        for path in sorted(directory.glob("*.md")):
            self.add_doc(path.stem, path.read_text(), path.name)

    def all_chunks(self):
        got = self.collection.get()
        return to_chunks(got["ids"], got["documents"], got["metadatas"])

    def search(self, query, k):
        got = self.collection.query(query_texts=[query], n_results=k)
        return to_chunks(got["ids"][0], got["documents"][0], got["metadatas"][0])
