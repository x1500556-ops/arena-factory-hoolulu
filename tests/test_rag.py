from factory.rag import TfidfIndex, answer, chunk_text, tokenize


def test_tokenize_drops_stopwords():
    tokens = tokenize("The factory is the best factory in the world")
    assert "the" not in tokens
    assert "factory" in tokens


def test_chunking_covers_document():
    text = ". ".join(f"Sentence number {i} about the factory." for i in range(50))
    chunks = chunk_text("d", "d.md", text, max_chars=200, overlap=40)
    assert len(chunks) > 1
    assert all(c.text for c in chunks)


def test_tfidf_ranks_relevant_document_first():
    index = TfidfIndex().fit(
        chunk_text("a", "a.md", "retention nudges keep customers coming back every month")
        + chunk_text("b", "b.md", "kubernetes ingress controller TLS termination notes")
    )
    hits = index.search("customer retention nudges", k=1)
    assert hits and hits[0][0].source == "a.md"


def test_answer_returns_citations():
    result = answer("What is the ping policy for the operator?", k=3)
    assert result["hits"], "expected corpus hits for ping policy"
    assert all("source" in hit for hit in result["hits"])
    assert "[1]" in result["context"]
