# Frontend image. The site is entirely static — HTML, one script, one
# stylesheet, the oil icons and the scraped data are all committed under docs/ —
# so there is nothing to build and the image is nginx plus a copy.
#
# This image is only for running the stack locally. github.io serves docs/ as it
# stands in the repository.
FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY docs/ /usr/share/nginx/html/

EXPOSE 80
