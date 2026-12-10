"""Ingestion: keeps our own database in sync with the site.

For every target in targets.json:
1. Search the site: only ids, 100 per request.
2. Delete listings that are gone from the site (json store + vector database).
3. Update last_seen of the listings that are still there.
4. Load the new listings (one request per listing) and add them to both databases.
"""
import logging

from ingestion.helpers import delete_ids, new_ids, read_db, read_targets, write_db
from retriever.embedding_process import EmbeddingProcess
from searcher.listing_source_register import get_listing_source
from shared.listing_store import ListingStore

logger = logging.getLogger(__name__)

IDS_PER_PAGE = 100      # DIM.RIA search gives 100 ids per page


def load_data(settings):
    source_class = get_listing_source(settings=settings)
    source = source_class(settings=settings)

    embedding_process = EmbeddingProcess(settings, source)

    targets = read_targets(settings, settings.current_source, source.criteria_model)

    for target in targets:
        source_ids = source.load_ids(target)

        # an empty answer can mean a problem on the site: then nothing must be deleted
        if not source_ids:
            logger.warning("The site gave no ids for the target %s, skipping it", target)
            continue

        all_db_ids = ListingStore(settings).read_ids()
        target_db_ids = []
        for item in read_db(settings, source, target):
            target_db_ids.append(item.listing.id)

        # delete only if all pages were read: if the last page was full,
        # the next pages can have more listings, and they are not gone
        if len(source_ids) < settings.source.max_pages * IDS_PER_PAGE:
            gone_ids = delete_ids(source_ids, target_db_ids)
            ListingStore(settings).delete(gone_ids)
            embedding_process.delete_listings(gone_ids)
            logger.info("Deleted %s listings that are gone from the site", len(gone_ids))
        else:
            logger.warning("Not all pages were read (source.max_pages), nothing is deleted")

        # ids that are not in the store are skipped here: new listings get last_seen in write_db
        ListingStore(settings).update_last_seen(source_ids)

        ids_to_load = new_ids(source_ids, all_db_ids)
        ids_to_load = ids_to_load[0:settings.ingestion.api_calls_restriction]

        new_listings = source.load_listings(ids_to_load)
        write_db(settings, new_listings)
        embedding_process.new_listings_to_db(new_listings)
        logger.info("Added %s new listings", len(new_listings))
