manuscript.pdf: manuscript.md references.bib
	pandoc manuscript.md \
	  --bibliography references.bib \
	  --citeproc \
	  --pdf-engine=xelatex \
	  -o manuscript.pdf

.PHONY: clean
clean:
	rm -f manuscript.pdf
