FROM nginx:1.29-alpine

# Our own nginx.conf replaces the image's (it does not include conf.d/).
RUN rm -f /etc/nginx/conf.d/default.conf
COPY nginx.conf /etc/nginx/nginx.conf

# Ports 20000-20199 are unprivileged, so nginx runs as the image's `nginx` user.
USER nginx
EXPOSE 20000-20199

# Bypass the image's entrypoint scripts (they rewrite conf.d, which we do not use).
ENTRYPOINT ["nginx", "-g", "daemon off;"]
